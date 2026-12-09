"""Settle close calls by comparing glyph shapes with renderings.

The metric matcher (``psfix.match``) cannot tell metric twins apart
(cmr and cmsl have the same widths and heights), and is unsure for fonts
of a few characters.  For the candidates near the top of its ranking,
this module renders the font at the document's resolution
(``psfix.render``: Metafont, or Ghostscript for Type 1-only fonts) and
compares each glyph with the original bitmap.

Per glyph, ``r`` is the number of differing pixels (after aligning the
ink boxes, with a little slack) divided by the ink in both images: 0 for
identical shapes, 1 for no overlap.  Measured (notes/matching.md): for
the true font, r is 0 when the document was made in the same mode, and
mostly under 0.15 otherwise; a slanted twin gives about 0.35.  The cost
is 0 for an identical glyph, else ``NOT_EXACT + SHAPE_WEIGHT * min(r,
SHAPE_CAP)`` nats: an exponential error model deliberately broader than
measured, plus a step, since an exact match is strong evidence of its
own (where the document's mode is not ljfour, no candidate is exact and
the step costs all of them the same).

The aim is a useful document, so the question is whether substituting
the best candidate would *look* right, not only whether its name is
certain:

- Candidates that draw the characters used almost alike (mean r between
  their renderings under ``LOOKALIKE``) count as one shape: either gives
  the same result, so a near-tie between them leaves the font sure.
- A best match at an odd size, or with a few escapements off by a pixel,
  is sure when its shapes match the original well (mean r at most
  ``GOOD_SHAPE``) and it leads the different-looking rivals by the
  usual margin.
- A best match whose shapes still differ a lot (mean r over
  ``POOR_SHAPE``) is weak, and so is one that could not be drawn.

The leading candidates are drawn until the best and its rival both have
shape evidence (or cannot be drawn: those get the best drawn
candidate's cost, so they stay rivals and keep the font flagged).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from . import bitmap, render
from .bitmap import Image
from .candidates import PRIOR_FREE, mag_prior
from .match import SURE_MARGIN, Match, Scored, distinct, judge, pk_resolution, same_shape

SHAPE_WEIGHT = 10.0
SHAPE_CAP = 0.5
NOT_EXACT = 1.5
WINDOW = 8.0           # render candidates within this many nats of the best
MAX_RENDER = 8
MAX_EXTRA = 24         # further renderings, until no undrawn candidate is within the margin
POOR_SHAPE = 0.25      # mean r above which the best match is not trusted
GOOD_SHAPE = 0.15      # mean r up to which an odd size or a missed escapement is forgiven
LOOKALIKE = 0.1        # mean r between two renderings below which they look the same


def ratio(orig: Image, cand: Image | None) -> float:
    if cand is None:
        return 1.0
    ink = orig.ink + cand.ink
    if ink == 0:
        return 0.0
    return bitmap.difference(orig, cand) / ink


def mean_ratio(a: dict[int, Image], b: dict[int, Image | None]) -> float:
    return sum(min(ratio(a[c], b[c]), 1.0) for c in a) / max(len(a), 1)


def glyph_cost(r: float) -> float:
    return 0.0 if r == 0 else NOT_EXACT + SHAPE_WEIGHT * min(r, SHAPE_CAP)


def refine(match: Match, compressed: bool, dpi: float, dvi_mag: int = 1000,
           cache: Path | None = None, renderer=render.render) -> Match:
    """Re-rank ``match`` with shape evidence for its leading candidates."""
    if not match.ranked:
        return match
    font = match.font
    originals = {c: bitmap.decode(g, compressed) for c, g in font.glyphs.items()}
    images: dict[str, dict[int, Image | None]] = {}
    tried: set[str] = set()

    def draw(s: Scored) -> Scored:
        tried.add(str(s.cand))
        glyphs = renderer(s.cand.name, pk_resolution(dpi, dvi_mag, s.cand.mag), cache,
                          design_pt=s.cand.tfm.design_size)
        if glyphs is None:
            return s
        imgs = {c: (glyphs[c].image if c in glyphs else None) for c in originals}
        images[str(s.cand)] = imgs
        cost = sum(glyph_cost(ratio(originals[c], imgs[c])) for c in originals)
        return replace(s, shape_cost=cost, rendered=True)

    lim = match.ranked[0].total + WINDOW
    new = [draw(s) if s.total < lim and len(tried) < MAX_RENDER else s for s in match.ranked]
    if not images:
        if match.status == "sure":
            match.status, match.kind = "weak", "unseen"
            match.reason = "shape not checked: no rendering of this font"
        return match

    alike: dict[tuple[str, str], bool] = {}

    def same(a, b) -> bool:
        if same_shape(a, b):
            return True
        ia, ib = images.get(str(a)), images.get(str(b))
        if ia is None or ib is None:
            return False
        key = (str(a), str(b))
        if key not in alike:
            alike[key] = all(ia[c] is not None and ib[c] is not None for c in ia) and (
                mean_ratio(ia, ib) < LOOKALIKE)
        return alike[key]

    def ranking(spent: bool = False) -> Match:
        drawn = [s for s in new if s.rendered]
        floor = min(s.shape_cost for s in drawn)
        # Once the rendering budget is spent, a candidate not yet drawn is
        # no likelier than the drawn rivals (they were drawn in metric
        # order), so it gets the best drawn rival's cost, not the leader's.
        # One that cannot be drawn at all keeps the leader's: unknown.
        skipped = floor
        if spent:
            top = min(drawn, key=Scored.key)
            rivals = [s.shape_cost for s in drawn if not same(top.cand, s.cand)]
            skipped = min(rivals, default=floor)
        floored = [s if s.rendered else
                   replace(s, shape_cost=floor if str(s.cand) in tried else skipped) for s in new]
        ranked = distinct(floored, same)
        # A look-alike at a round size is a likelier name than a fitted
        # scale that draws the same characters (Report-611 FE: cmsy8 at
        # 1X, not at 8.16pt).
        lead = ranked[0]
        if mag_prior(lead.cand.mag) >= PRIOR_FREE:
            round_ = [s for s in floored if mag_prior(s.cand.mag) < PRIOR_FREE
                      and s.total < lead.total + SURE_MARGIN and same(lead.cand, s.cand)]
            if round_:
                ranked[0] = min(round_, key=Scored.key)
        return judge(Match(font, ranked))

    result = ranking()
    for _ in range(MAX_EXTRA):
        lim = result.best.total + SURE_MARGIN
        lead = [s for s in result.ranked if s.total < lim and not s.rendered and str(s.cand) not in tried]
        if not lead:
            break
        new = [draw(s) if str(s.cand) == str(lead[0].cand) else s for s in new]
        result = ranking()
    else:
        result = ranking(spent=True)

    best = result.best
    if not best.rendered:
        if result.status == "sure":
            result.status, result.kind = "weak", "unseen"
            result.reason = "shape not checked: no rendering of this font"
        return result
    fit = mean_ratio(originals, images[str(best.cand)])
    if fit > POOR_SHAPE:
        if result.status == "sure":
            result.status, result.kind = "weak", "shape"
            result.reason = f"best fit, but its shapes differ (mean r {fit:.2f})"
    elif (result.kind in ("odd", "dx") and fit <= GOOD_SHAPE
          and result.margin >= SURE_MARGIN):
        result.status = "sure"
        result.reason = result.reason.replace("; shapes compared", "") + f", but shapes match (mean r {fit:.2f})"
    looks = [s for s in new if s.rendered and not same_shape(s.cand, best.cand)
             and s.total < best.total + SURE_MARGIN and same(best.cand, s.cand)]
    if looks and result.status == "sure":
        result.reason += f"; {min(looks, key=Scored.key).cand} looks the same"
    return result
