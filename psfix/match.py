"""Name a bitmap font from its metrics: escapements and ink boxes.

Each glyph is a piece of evidence, scored as a cost in nats (minus the
log of its likelihood, relative to a perfect fit) under the hypothesis
that a candidate (a TFM at a magnification) is the font.  For each glyph:

- the escapement predicted by the TFM is a whole number of pixels,
  ``floor(width * pixels_per_unit + 0.5)``; it is compared with the
  file's ``dx``;
- the bitmap's top and bottom (rows above and below the baseline) are
  compared with the TFM height and depth.  Ink overshoots the TFM box
  (round letters, rounding up), so the expected difference is 0 to
  +2 pixels, rarely negative.

The cost tables come from fonts whose names dvips recorded (see
notes/matching.md).  Every cost is capped, so a glyph that differs (an
older version of the font, a rounding quirk) costs a bounded amount and
cannot outweigh the rest.  A candidate's score is the sum over glyphs
plus a prior for its magnification (see ``candidates.mag_prior``).

Confidence is the margin between the best candidate and the best rival
*of a different shape*: a different TFM, or the same one at a size more
than 1% off.  The margin is a log likelihood ratio: 3 nats is odds of
about 20 to 1.  Metric twins (cmr and cmsl, say) have identical metrics,
so their margin is zero; the metrics alone never choose between them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .candidates import PRIOR_FREE, Candidate, Context, all_mags, mag_prior
from .dvips import BitmapFont
from .tfm import TFM

# Escapement error (|dx - predicted|, px) -> cost.  Measured: 306 of 314
# exact, the rest 1 px out.
DX_COST = (0.0, 3.6, 5.3)
DX_CAP = 6.0
# Ink minus TFM (px, rounded), top or bottom -> cost.  Measured over 2467
# glyphs: 0: 48%, +1: 33%, +2: 10%, +3: 2%, -1: 2%, others under 1%.
BOX_COST = {-1: 3.2, 0: 0.0, 1: 0.37, 2: 1.57, 3: 3.2}
BOX_CAP = 3.9
SURE_MARGIN = 3.0        # nats between the best and the best rival
POOR_MEAN = 1.0          # mean escapement error (px) above which nothing fits
KEEP_RANKED = 40       # the shape stage may promote a candidate from far down


def dx_cost(d: int) -> float:
    return DX_COST[d] if d < len(DX_COST) else DX_CAP


def box_cost(delta: float) -> float:
    return BOX_COST.get(round(delta), BOX_CAP)


@dataclass(frozen=True)
class Scored:
    cand: Candidate
    dx_cost: float       # escapement evidence, nats
    box_cost: float      # ink-box evidence, nats
    dx_exact: int        # glyphs whose escapement is exactly predicted
    dx_error: int        # total escapement error, px
    shape_cost: float = 0.0   # glyph-shape evidence, nats (see psfix.shape)
    rendered: bool = False    # whether shape_cost was measured
    fit: float | None = None  # mean shape difference r from the original, if drawn

    @property
    def cost(self) -> float:
        """Evidence cost, without the prior."""
        return self.dx_cost + self.box_cost + self.shape_cost

    @property
    def total(self) -> float:
        return self.cost + self.cand.prior

    def key(self):
        return (round(self.total, 9), self.cand.prior, self.cand.name, self.cand.mag)


@dataclass
class Match:
    font: BitmapFont
    ranked: list[Scored] = field(default_factory=list)   # best first, distinct shapes
    status: str = "none"     # "sure", "weak", or "none" (keep as bitmap)
    reason: str = ""
    kind: str = ""           # which rule set the status: see judge()
    fit: float | None = None  # the best's mean shape difference r, if drawn (psfix.shape)
    # Drawn candidates that draw the characters used like the best (mean r
    # under shape.LOOKALIKE between them) and fit nearly as well: the same
    # output under another name.
    alike: list[Scored] = field(default_factory=list)
    # For a font that is not sure, what kind of doubt (psfix.shape.doubt):
    # "variant" (the rival draws the characters used like the best, as far
    # as the original shows), "identity" (it draws something else), or ""
    # (not known); and in words.
    doubt: str = ""
    doubt_reason: str = ""

    @property
    def best(self) -> Scored | None:
        return self.ranked[0] if self.ranked else None

    @property
    def rival(self) -> Scored | None:
        return self.ranked[1] if len(self.ranked) > 1 else None

    @property
    def margin(self) -> float:
        if not self.ranked:
            return 0.0
        if len(self.ranked) == 1:
            return math.inf
        return self.ranked[1].total - self.ranked[0].total

    def tied(self, within: float = SURE_MARGIN) -> list[Scored]:
        """Candidates within ``within`` of the best (the best included)."""
        if not self.ranked:
            return []
        lim = self.ranked[0].total + within
        return [s for s in self.ranked if s.total < lim]


def same_shape(a: Candidate, b: Candidate) -> bool:
    return a.name == b.name and abs(a.size_pt / b.size_pt - 1) <= 0.01


def pk_resolution(dpi: float, dvi_mag: int, mag: float) -> int:
    """The resolution the PK font was made at, as mktexpk rounds it."""
    return round(dpi * dvi_mag / 1000 * mag)


def _score(font: BitmapFont, t: TFM, mag: float, dpi: float, dvi_mag: int,
           preferred: bool = False, context: Context = Context()) -> Scored:
    ppu = pk_resolution(dpi, dvi_mag, mag) / 72.27 * t.design_size   # pixels per design unit
    dxc = boxc = 0.0
    exact = err = 0
    for g in font.glyphs.values():
        pred = math.floor(t.widths[g.code] * ppu + 0.5)
        d = abs(g.dx - pred)
        exact += d == 0
        err += d
        dxc += dx_cost(d)
        top = t.heights.get(g.code, 0.0) * ppu
        bottom = t.depths.get(g.code, 0.0) * ppu
        boxc += box_cost(g.voff - top) + box_cost((g.height - g.voff) - bottom)
    cand = Candidate(t, mag, preferred, context.off_size(t.design_size * mag), context.off_family(t.name))
    return Scored(cand, dxc, boxc, exact, err)


def _plausible_mags(font: BitmapFont, t: TFM, dpi: float, dvi_mag: int,
                    mags: tuple[float, ...]) -> list[float]:
    """Magnifications near the one that best fits the escapements."""
    base = dpi * dvi_mag / 1000 / 72.27 * t.design_size
    sw2 = sum(t.widths[c] ** 2 for c in font.glyphs)
    if sw2 == 0 or base == 0:
        return []
    swd = sum(t.widths[g.code] * g.dx for g in font.glyphs.values())
    best = swd / (base * sw2)
    total_dx = sum(abs(g.dx) for g in font.glyphs.values())
    window = 0.03 + 2.0 / max(total_dx, 1)
    near = [m for m in mags if abs(m - best) <= window * best]
    # The fitted scale, and the nearest round size ("at 7pt"), so that a
    # font used at an odd size is still a candidate (at a high prior)
    # rather than silently missing.
    for size in (best * t.design_size, round(best * t.design_size * 2) / 2):
        free = round(size / t.design_size, 4)
        if (free > 0 and abs(free / best - 1) <= window
                and not any(abs(m / free - 1) < 0.002 for m in mags + tuple(near))):
            near.append(free)
    return near


def score_all(font: BitmapFont, tfms: list[TFM], dpi: float, dvi_mag: int = 1000,
              mags: tuple[float, ...] | None = None, prefer: tuple[float, ...] = (),
              fit: bool = True, context: Context = Context()) -> list[Scored]:
    """Every plausible (TFM, magnification) for the font, scored.  With
    ``fit`` false, exactly ``mags`` are tried (no fitted scales)."""
    base = all_mags() if mags is None else mags
    mags = base + tuple(m for m in prefer if m not in base)
    codes = set(font.glyphs)
    scored: list[Scored] = []
    for t in tfms:
        if not codes <= t.widths.keys():
            continue
        tried = _plausible_mags(font, t, dpi, dvi_mag, mags) if fit else list(mags)
        for m in tried:
            scored.append(_score(font, t, m, dpi, dvi_mag, preferred=m in prefer, context=context))
    return scored


def match_font(font: BitmapFont, tfms: list[TFM], dpi: float, dvi_mag: int = 1000,
               mags: tuple[float, ...] | None = None, prefer: tuple[float, ...] = (),
               context: Context = Context()) -> Match:
    """Rank candidates for one font by metric evidence, and judge confidence.
    ``context``: what the document's sure fonts say (``candidates.Context``)."""
    return judge(Match(font, distinct(score_all(font, tfms, dpi, dvi_mag, mags, prefer,
                                                context=context))))


def distinct(scored: list[Scored], same=same_shape, keep: int = KEEP_RANKED) -> list[Scored]:
    """Sort, and keep the best of each group of same-shaped candidates."""
    ranked: list[Scored] = []
    for s in sorted(scored, key=Scored.key):
        if not any(same(s.cand, r.cand) for r in ranked):
            ranked.append(s)
            if len(ranked) >= keep:
                break
    return ranked


def judge(match: Match) -> Match:
    """Set status and reason from the ranking."""
    best = match.best
    n = len(match.font.glyphs)
    if best is None:
        match.status, match.reason, match.kind = "none", "no candidate has all its characters", "none"
        return match
    mean = best.dx_error / max(n, 1)
    if mean > POOR_MEAN:
        match.status, match.kind = "none", "poor"
        match.reason = f"poor fit (escapements off by {mean:.2f} px on average)"
    elif mag_prior(best.cand.mag) >= PRIOR_FREE:
        match.status, match.kind = "weak", "odd"
        match.reason = f"fits only at an odd size, {best.cand.size_pt:.2f}pt"
    elif n - best.dx_exact > 1 + 0.1 * n:
        match.status, match.kind = "weak", "dx"
        match.reason = f"only {best.dx_exact} of {n} escapements fit exactly"
    elif match.margin >= SURE_MARGIN:
        match.status, match.kind = "sure", "margin"
        match.reason = f"margin {match.margin:.1f} over {match.rival.cand if match.rival else 'none'}"
    else:
        match.status, match.kind = "weak", "close"
        how = "" if match.rival.rendered else ", shape unknown"
        match.reason = f"{match.rival.cand} fits about as well (margin {match.margin:.1f}{how})"
    if best.rendered:
        match.reason += "; shapes compared"
    return match


__all__ = ["Match", "Scored", "match_font", "judge", "same_shape", "pk_resolution", "mag_prior"]
