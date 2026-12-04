"""Settle close calls by comparing glyph shapes with Metafont renderings.

The metric matcher (``psfix.match``) cannot tell metric twins apart
(cmr and cmsl have the same widths and heights), and is unsure for fonts
of a few characters.  For the candidates near the top of its ranking,
this module renders the font with Metafont at the document's resolution
(``psfix.render``) and compares each glyph with the original bitmap.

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

A candidate Metafont cannot draw gets the best rendered candidate's
cost: its shape is unknown, so it stays a rival and the font stays
flagged; if it comes out best, it is reported weak.  So is a best match
whose shapes still differ a lot (mean r over ``POOR_SHAPE``).
Candidates whose renderings of the characters used are pixel-identical
count as one shape: either gives the same result.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from . import bitmap, render
from .bitmap import Image
from .match import Match, Scored, distinct, judge, pk_resolution, same_shape

SHAPE_WEIGHT = 10.0
SHAPE_CAP = 0.5
NOT_EXACT = 1.5
WINDOW = 8.0           # render candidates within this many nats of the best
MAX_RENDER = 8
POOR_SHAPE = 0.25      # mean r above which the best match is not trusted


def ratio(orig: Image, cand: Image | None) -> float:
    if cand is None:
        return 1.0
    ink = orig.ink + cand.ink
    if ink == 0:
        return 0.0
    return bitmap.difference(orig, cand) / ink


def glyph_cost(r: float) -> float:
    return 0.0 if r == 0 else NOT_EXACT + SHAPE_WEIGHT * min(r, SHAPE_CAP)


def refine(match: Match, compressed: bool, dpi: float, dvi_mag: int = 1000,
           cache: Path | None = None, renderer=render.render) -> Match:
    """Re-rank ``match`` with shape evidence for its leading candidates."""
    if not match.ranked:
        return match
    font = match.font
    originals = {c: bitmap.decode(g, compressed) for c, g in font.glyphs.items()}
    lim = match.ranked[0].total + WINDOW
    images: dict[str, dict[int, Image | None]] = {}
    new: list[Scored] = []
    for s in match.ranked:
        if s.total >= lim or len(images) >= MAX_RENDER:
            new.append(s)
            continue
        glyphs = renderer(s.cand.name, pk_resolution(dpi, dvi_mag, s.cand.mag), cache)
        if glyphs is None:
            new.append(s)
            continue
        imgs = {c: (glyphs[c].image if c in glyphs else None) for c in originals}
        images[str(s.cand)] = imgs
        cost = sum(glyph_cost(ratio(originals[c], imgs[c])) for c in originals)
        new.append(replace(s, shape_cost=cost, rendered=True))
    if not images:
        if match.status == "sure":
            match.status = "weak"
            match.reason = "shape not checked: Metafont cannot draw this font"
        return match
    floor = min(s.shape_cost for s in new if s.rendered)
    new = [s if s.rendered else replace(s, shape_cost=floor) for s in new]

    def same(a, b) -> bool:
        if same_shape(a, b):
            return True
        ia, ib = images.get(str(a)), images.get(str(b))
        if ia is None or ib is None:
            return False
        return all(ia[c] is not None and ib[c] is not None
                   and bitmap.difference(ia[c], ib[c], slack=0) == 0 for c in ia)

    result = judge(Match(font, distinct(new, same)))
    best = result.best
    if best is not None and not best.rendered and result.status == "sure":
        result.status = "weak"
        result.reason = "shape not checked: Metafont cannot draw this font"
    elif best is not None and best.rendered and result.status == "sure":
        mean = sum(min(ratio(originals[c], images[str(best.cand)][c]), 1.0)
                   for c in originals) / len(originals)
        if mean > POOR_SHAPE:
            result.status = "weak"
            result.reason = f"best fit, but its shapes differ (mean r {mean:.2f})"
    return result
