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

Once a candidate is drawn, its rendering shows where the TFM box is
not tight: the TFM box of a symbol (a centred dot, a circle piece, a big
operator) can be far from its ink, so the TFM made even the true font
pay the cap there.  For those glyph edges the box cost compares the
original's ink with the rendering's instead (``ink_box_cost``).  The
shape comparison aligns ink boxes, so the box is the only evidence of
vertical position.

The leading candidates are drawn until the best and its rival both have
shape evidence (or cannot be drawn: those get the best drawn
candidate's cost, so they stay rivals and keep the font flagged).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from . import bitmap, candidates, render
from .bitmap import Image
from .candidates import PRIOR_FREE, mag_prior
from .match import (SURE_MARGIN, Match, Scored, _score, box_cost, distinct, judge,
                    pk_resolution, same_shape)

SHAPE_ONLY_WINDOW = 0.12   # magnifications tried around the one the ink height suggests

SHAPE_WEIGHT = 10.0
SHAPE_CAP = 0.5
NOT_EXACT = 1.5
WINDOW = 8.0           # render candidates within this many nats of the best
MAX_RENDER = 8
MAX_EXTRA = 24         # further renderings, while an undrawn candidate could beat the leader
MAX_EXPLORE = 60       # the same, while the leader's shapes are poor (r over POOR_SHAPE)
POOR_SHAPE = 0.25      # mean r above which the best match is not trusted
GOOD_SHAPE = 0.15      # mean r up to which an odd size or a missed escapement is forgiven
LOOKALIKE = 0.1        # mean r between two renderings below which they look the same

# Ink top or bottom of the original minus the rendering's (px) -> cost.
# Measured on fonts named by dvips comments (4038 glyphs, ljfour): 99.5%
# equal.  On fonts named sure by a margin of 6 nats in documents of other
# modes (48760 glyphs): 85% equal, 14% -1 (thinner strokes), 1.5% -2,
# under 0.5% +1.  The one-pixel differences are systematic (a document's
# mode makes many glyphs thinner at once), not independent per glyph: at
# 1 nat each, cmr7 lost to cmbx10 at 0.7X over 9 glyphs of ph.ps (whose
# ink edges happen to fall where the original's do).  So one pixel costs
# little, as an overshoot does in the TFM model; two or more is evidence.
INK_BOX_COST = {0: 0.0, -1: 0.3, 1: 0.3, -2: 2.0, 2: 2.0}
INK_BOX_CAP = 3.9       # as match.BOX_CAP
TIGHT = (0, 1)          # rendering's ink minus TFM box (px) where the TFM box is trusted


def ratio(orig: Image, cand: Image | None) -> float:
    if cand is None:
        return 1.0
    ink = orig.ink + cand.ink
    if ink == 0:
        return 0.0
    return bitmap.difference(orig, cand) / ink


def mean_ratio(a: dict[int, Image], b: dict[int, Image | None]) -> float:
    return sum(min(ratio(a[c], b[c]), 1.0) for c in a) / max(len(a), 1)


def ink_edges(image: Image, voff: int) -> tuple[int, int] | None:
    """Rows of ink above and below the baseline; ``voff`` is the top row's
    height above it (dvips's and GF's convention alike)."""
    box = image.ink_box()
    if box is None:
        return None
    _, y0, _, y1 = box
    return voff - y0, y1 - voff


def ink_box_cost(orig: Image, orig_voff: int, cand, tfm_edges: tuple[float, float] | None = None) -> float:
    """Box cost of one glyph, given a rendering (a GFGlyph, or None).

    Per edge (top, bottom): where the rendering shows the TFM box to be
    tight (its ink on the box or one pixel beyond, as for 81% of glyphs),
    the TFM's evidence stands: it is the sharper measure, since ink almost
    never falls inside a TFM box, and that separates neighbouring sizes.
    Elsewhere (a centred dot, a circle piece, Devanagari's head line 3 px
    above the TFM height) the original's ink is compared with the
    rendering's: the TFM model would charge even an exact rendering.
    """
    a = ink_edges(orig, orig_voff)
    b = ink_edges(cand.image, cand.voff) if cand is not None else None
    if a is None and b is None:
        return 0.0
    if a is None or b is None:
        return 2 * INK_BOX_CAP
    cost = 0.0
    for i, (o, r) in enumerate(zip(a, b)):
        if tfm_edges is not None and round(r - tfm_edges[i]) in TIGHT:
            cost += box_cost(o - tfm_edges[i])
        else:
            cost += INK_BOX_COST.get(o - r, INK_BOX_CAP)
    return cost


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
    tfm_box: dict[str, float] = {}     # box costs from the TFM, before drawing
    dropped: set[str] = set()

    def draw(s: Scored) -> Scored:
        tried.add(str(s.cand))
        glyphs = renderer(s.cand.name, pk_resolution(dpi, dvi_mag, s.cand.mag), cache,
                          design_pt=s.cand.tfm.design_size)
        if glyphs is None:
            # An extended font is only a candidate on shape evidence; one
            # that cannot be drawn drops out (a default font stays, as an
            # unknown that keeps the doubt).
            if s.cand.tfm.extended:
                dropped.add(str(s.cand))
            return s
        imgs = {c: (glyphs[c].image if c in glyphs else None) for c in originals}
        images[str(s.cand)] = imgs
        cost = sum(glyph_cost(ratio(originals[c], imgs[c])) for c in originals)
        tfm_box[str(s.cand)] = s.box_cost
        t = s.cand.tfm
        ppu = pk_resolution(dpi, dvi_mag, s.cand.mag) / 72.27 * t.design_size
        box = sum(ink_box_cost(originals[c], font.glyphs[c].voff, glyphs.get(c),
                               (t.heights.get(c, 0.0) * ppu, t.depths.get(c, 0.0) * ppu))
                  for c in originals)
        return replace(s, shape_cost=cost, box_cost=box, rendered=True,
                       fit=mean_ratio(originals, imgs))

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
        # A candidate that cannot be drawn is assumed to draw as well as
        # the best drawn candidate (by total, not the lowest shape cost of
        # any: a drawn rival with better shapes but worse metrics must not
        # lend its shape cost to undrawable twins of the leader).
        top = min(drawn, key=Scored.key)
        floor = top.shape_cost
        # Once the rendering budget is spent, a candidate not yet drawn is
        # no likelier than the drawn rivals (they were drawn in metric
        # order), and no better than the leader.
        skipped = floor
        if spent:
            rivals = [s.shape_cost for s in drawn if not same(top.cand, s.cand)]
            skipped = max(floor, min(rivals, default=floor))
        # A drawn candidate's box cost is measured against its rendering,
        # an undrawn one's against its TFM.  A metric twin of the leader
        # (the same TFM box evidence) takes the leader's measured box
        # cost, so that drawing the leader does not by itself put the
        # twin behind; other candidates keep their TFM's evidence.
        twin_box = tfm_box.get(str(top.cand))

        def undrawn(s: Scored) -> Scored:
            box = top.box_cost if twin_box is not None and abs(s.box_cost - twin_box) < 1e-9 else s.box_cost
            return replace(s, shape_cost=floor if str(s.cand) in tried else skipped, box_cost=box)
        floored = [s if s.rendered else undrawn(s) for s in new if str(s.cand) not in dropped]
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

    # Draw, in metric order, the undrawn candidates within the margin of
    # the leader.  Normally an undrawn candidate is costed with the
    # leader's shapes (the floor).  While the leader's shapes are poor,
    # the true font has likely not been drawn yet, so the bound is
    # optimistic (an undrawn candidate's shape cost could be 0) and the
    # budget larger: fasc6a's chess20 matches exactly, behind 30 chess
    # fonts with lower priors.  Not always optimistic: in documents made
    # in another mode, fitted sizes drawn that way fit the shapes a little
    # better than the true font and displace it (degree.ps Fg: cmti9 at
    # 1.08X over cmti10, 59/59 escapements).
    result = ranking()
    extra = 0
    while True:
        best = result.best
        fit = mean_ratio(originals, images[str(best.cand)]) if best.rendered else 1.0
        explore = fit > POOR_SHAPE
        cap = MAX_EXPLORE if explore else MAX_EXTRA
        lim = best.total + SURE_MARGIN
        pool = new if explore else result.ranked
        # Undrawn candidates are judged by their TFM box, drawn ones by
        # their rendering where the TFM box is not tight; one that could
        # come within the margin once its box is measured as well as the
        # leader's is worth drawing (thesis.ps Fy: cmbx10 at 2.488X, behind
        # cmbx12 at a fitted 2.1056X).
        lead = [s for s in pool if not s.rendered and str(s.cand) not in tried
                and s.total - max(0.0, s.box_cost - best.box_cost) < lim]
        if not lead:
            break
        if extra >= cap:
            result = ranking(spent=True)
            break
        nxt = str(min(lead, key=Scored.key).cand)
        new = [draw(s) if str(s.cand) == nxt else s for s in new]
        extra += 1
        result = ranking()

    best = result.best
    if not best.rendered:
        if result.status == "sure":
            result.status, result.kind = "weak", "unseen"
            result.reason = "shape not checked: no rendering of this font"
        return result
    fit = mean_ratio(originals, images[str(best.cand)])
    result.fit = fit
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
    result.alike = sorted(looks, key=Scored.key)
    if looks and result.status == "sure":
        result.reason += f"; {result.alike[0].cand} looks the same"
    if result.status != "sure":
        result.doubt, result.doubt_reason = doubt(result, originals, images)
    return result


# Two renderings this much further apart than the best is from the
# original still count as alike: r is measured to about 0.02.
VARIANT_SLACK = 0.02


def doubt(m: Match, originals: dict[int, Image], images: dict[str, dict[int, Image | None]],
          names=render.glyph_names) -> tuple[str, str]:
    """What kind of doubt a font that is not sure is in: ("variant", why)
    when the best and its rival draw the characters used alike, as far as
    the original can tell (the renderings are no further apart than the
    best is from the original), so that either gives the same-looking
    output (cmr6 against cmr5 at 1.095X); ("identity", why) when they draw
    something visibly different (a centred dot against an asterisk);
    ("", "") when a rendering is missing.  A best that fits poorly (r over
    ``POOR_SHAPE``) is never a variant: the original says little then.  Glyph names from the Type 1
    encodings, where both fonts have them, say which characters differ.

    Measured on the corpus (notes/matching.md, 16 Dec 2026): of 112 weak
    fonts outside Knuth's drafts, 59 were variants.
    """
    best, rival = m.best, m.rival
    if best is None or rival is None or not best.rendered or not rival.rendered:
        return "", ""
    ib, ir = images.get(str(best.cand)), images.get(str(rival.cand))
    if ib is None or ir is None:
        return "", ""
    fit = best.fit if best.fit is not None else mean_ratio(originals, ib)
    complete = all(ib[c] is not None and ir[c] is not None for c in originals)
    between = mean_ratio(ib, ir) if complete else 1.0
    if fit <= POOR_SHAPE and between <= max(fit, LOOKALIKE) + VARIANT_SLACK:
        return "variant", (f"{rival.cand} draws them alike (r {between:.2f} between the two, "
                           f"{fit:.2f} from the original)")
    nb, nr = names(best.cand.name), names(rival.cand.name)
    pairs = [(nb.get(c), nr.get(c)) for c in sorted(originals)] if nb and nr else []
    other = [(a, b) for a, b in pairs if a != b]
    if other:
        shown = ", ".join(f"{a or '?'}/{b or '?'}" for a, b in other[:3])
        return "identity", f"{rival.cand} draws other characters ({shown})"
    return "identity", (f"{rival.cand} draws them differently (r {between:.2f} between the two, "
                        f"{fit:.2f} from the original)")


def unusable_escapements(font) -> str | None:
    """Why the escapements cannot identify the font, or None if they can."""
    if all(g.dx == 0 for g in font.glyphs.values()):
        return "every escapement is 0 (an overlay or accent font)"
    return None


def by_shape(font, tfms, compressed: bool, dpi: float, dvi_mag: int = 1000,
             cache: Path | None = None, why: str = "", renderer=render.render,
             context: candidates.Context = candidates.Context()) -> Match:
    """Name a font by its glyph shapes alone, for when its escapements are
    unusable: all 0 (overlay fonts), or fitting no font (some 1990s msbm
    bitmaps advance one pixel more per character code; their shapes are
    msbm exactly).  The scale comes from the tallest glyph's ink height
    against the TFM's height plus depth; the ink boxes and priors order the
    candidates, which ``refine`` then draws and judges.
    """
    origs = {c: bitmap.decode(g, compressed).crop() for c, g in font.glyphs.items()}
    tall = max(origs, key=lambda c: origs[c].height)
    if origs[tall].height == 0:
        return Match(font, status="none", reason="blank glyphs", kind="none")
    px_per_pt = dpi * dvi_mag / 1000 / 72.27
    scored: list[Scored] = []
    for t in tfms:
        if not font.glyphs.keys() <= t.widths.keys():
            continue
        hd = (t.heights[tall] + t.depths[tall]) * t.design_size * px_per_pt
        if hd <= 0:
            continue
        est = origs[tall].height / hd
        mags = {m for m in candidates.all_mags() if abs(m / est - 1) <= SHAPE_ONLY_WINDOW}
        mags.add(round(est, 4))
        for m in sorted(mags):
            s = _score(font, t, m, dpi, dvi_mag, context=context)
            # Escapements carry no evidence here: count them as fitting.
            scored.append(replace(s, dx_cost=0.0, dx_exact=len(font.glyphs), dx_error=0))
    if not scored:
        return Match(font, status="none", kind="none",
                     reason=f"no candidate has all its characters ({why})")
    m = refine(judge(Match(font, distinct(scored))), compressed, dpi, dvi_mag, cache, renderer)
    m.reason = f"named by shape alone: {why}; {m.reason}"
    return m
