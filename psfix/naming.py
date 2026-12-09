"""Name every bitmap font in a dvips file.

For each font, in order:

1. an entry in the mapping files (``[fonts]``) wins;
2. else dvips's own ``%DVIPSBitmapFont`` comment, with the magnification
   snapped to a magstep when within 0.5%;
3. else the matcher: metrics (``psfix.match``), then shapes
   (``psfix.shape``).

Only fonts named with good evidence are substituted: those given in a
map or comment, and guesses judged "sure".  Weak guesses are reported
and kept as bitmaps unless the caller accepts them.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from pathlib import Path

from . import candidates, explain, match, shape
from .candidates import Candidate
from .dvips import BitmapFont, DvipsFile
from .mapping import FontSpec, Mapping
from .match import Match, Scored


@dataclass
class Naming:
    font: BitmapFont
    source: str                 # "map", "comment", or "guess"
    status: str                 # "sure", "weak", "none", or "keep"
    cand: Candidate | None = None
    match: Match | None = None
    reason: str = ""
    accepted: bool = False      # a weak guess the user accepted
    missing: str = ""           # the font dvips named, when it is not installed
    notes: list[str] = field(default_factory=list)   # why it may stay a bitmap (psfix.explain)

    @property
    def substitute(self) -> bool:
        """Whether this font is to be replaced by the named one."""
        return self.cand is not None and (self.status == "sure" or self.accepted)

    @property
    def margin(self) -> float:
        return self.match.margin if self.match else float("inf")


def _fit(font: BitmapFont, dvi: DvipsFile, cand: Candidate) -> str:
    s = match._score(font, cand.tfm, cand.mag, dvi.resolution[0], dvi.mag)
    return f"{s.dx_exact}/{len(font.glyphs)} escapements fit"


def _from_spec(font: BitmapFont, dvi: DvipsFile, spec: FontSpec,
               mapping: Mapping, shapes: bool, cache: Path | None) -> Naming:
    if spec.keep:
        return Naming(font, "map", "keep", reason="kept as a bitmap by the map")
    dpi = dvi.resolution[0]
    if len(spec.alternatives) == 1 and spec.alternatives[0].is_exact:
        alt = spec.alternatives[0]
        found = candidates.find_tfms(alt.pattern)
        if not found:
            return Naming(font, "map", "none", reason=f"no TFM file named {alt.pattern}")
        t = found[0]
        mag = alt.mag if alt.mag is not None else alt.size_pt / t.design_size
        cand = Candidate(t, round(mag, 6))
        missing = set(font.glyphs) - t.widths.keys()
        if missing:
            return Naming(font, "map", "none", cand,
                          reason=f"{t.name} lacks character(s) {sorted(missing)}")
        return Naming(font, "map", "sure", cand, reason="given in the map; " + _fit(font, dvi, cand))
    # Alternatives or patterns: let the evidence choose among them only.
    scored: list[Scored] = []
    for alt in spec.alternatives:
        pool = candidates.find_tfms(alt.pattern)
        pool = [t for t in pool if not any(fnmatch.fnmatchcase(t.name, x) for x in mapping.exclude)]
        for t in pool:
            if alt.size_pt is not None:
                mags, fit = (alt.size_pt / t.design_size,), False
            elif alt.mag is not None:
                mags, fit = (alt.mag,), False
            else:
                mags, fit = None, True
            scored += match.score_all(font, [t], dpi, dvi.mag, mags, mapping.magnifications, fit)
    m = match.judge(Match(font, match.distinct(scored)))
    if shapes:
        m = shape.refine(m, dvi.compressed, dpi, dvi.mag, cache)
    if m.best is None:
        return Naming(font, "map", "none", match=m, reason=f"nothing in {spec} fits: {m.reason}")
    return Naming(font, "map", m.status, m.best.cand, m, f"chosen from {spec}: {m.reason}")


def _from_comment(font: BitmapFont) -> Naming:
    c = font.comment
    found = candidates.find_tfms(c.tfm)
    if not found:
        return Naming(font, "comment", "none", reason=f"dvips named {c.tfm}, but its TFM is not installed")
    t = found[0]
    cand = Candidate(t, candidates.snap_mag(c.size_pt / t.design_size))
    return Naming(font, "comment", "sure", cand, reason="named by dvips")


def guess(font: BitmapFont, dvi: DvipsFile, tfms: list, *, shapes: bool = True,
          cache: Path | None = None, prefer: tuple[float, ...] = (),
          exclude: tuple[str, ...] = (), extended: bool = True,
          context: candidates.Context = candidates.Context()) -> Match:
    """Name one font from the evidence: the default candidates first, then,
    only if they don't explain it, the extended set (psfix.profile).

    The extended set is searched only when the default candidates leave
    the font weak or unnamed.  A sure default font (its shapes are not
    poor) gives the right-looking result already; searching 6000 more
    fonts would mostly find near-twins (Polish, Czech or Concrete
    Computer Modern) that fit by chance and cast doubt on it.  And every extended
    candidate costs at least ``PRIOR_EXTENDED`` nats, so when the best
    default costs less than that minus the margin, none could be a rival.

    ``context`` holds the sizes and families of the document's other sure
    fonts; a candidate at a size or of a family not among them costs
    ``PRIOR_OFF_CONTEXT`` or ``PRIOR_NEW_FAMILY``.
    """
    dpi = dvi.resolution[0]

    def run(pool) -> Match:
        m = match.match_font(font, pool, dpi, dvi.mag, prefer=prefer, context=context)
        return shape.refine(m, dvi.compressed, dpi, dvi.mag, cache) if shapes else m

    def by_shape(why: str) -> Match:
        return shape.by_shape(font, tfms, dvi.compressed, dpi, dvi.mag, cache, why, context=context)

    why = shape.unusable_escapements(font)
    if why and shapes:
        return by_shape(why)
    m = run(tfms)
    if m.status != "sure" and extended and not (
            m.best is not None and m.best.total + match.SURE_MARGIN <= candidates.PRIOR_EXTENDED):
        more = candidates.extended_for(font, dpi, dvi.mag, tfms, exclude)
        if more:
            m = run(list(tfms) + more)
    if m.status == "none" and m.kind == "poor" and shapes:
        # The escapements fit no font: try the shapes alone.
        s = by_shape(f"the escapements fit no font ({m.reason})")
        if s.status == "sure" or (s.fit is not None and s.fit <= shape.POOR_SHAPE):
            return s
    return m


def name_fonts(dvi: DvipsFile, mapping: Mapping | None = None, *, shapes: bool = True,
               cache: Path | None = None, accept_weak: bool = False,
               use_comments: bool = True, extended: bool = True) -> list[Naming]:
    mapping = mapping or Mapping()
    tfms = None
    out = []

    def guess_one(font, context=candidates.Context()):
        nonlocal tfms
        if tfms is None:
            tfms = candidates.tfm_set(mapping.include, mapping.exclude)
        return guess(font, dvi, tfms, shapes=shapes, cache=cache, prefer=mapping.magnifications,
                     exclude=mapping.exclude, extended=extended, context=context)

    for font in dvi.fonts:
        spec = mapping.fonts.get(font.key)
        if spec is not None:
            n = _from_spec(font, dvi, spec, mapping, shapes, cache)
        else:
            n = _from_comment(font) if font.comment and use_comments else None
            if n is None or n.cand is None:
                # No comment, or it names a font that is not installed:
                # guess an installed font that draws the same characters.
                m = guess_one(font)
                reason = m.reason if n is None else f"{n.reason}; guessed instead: {m.reason}"
                n = Naming(font, "guess", m.status, m.best.cand if m.best else None, m, reason,
                           missing=font.comment.tfm if n is not None else "")
        out.append(n)
    out = [_in_context(n, out, guess_one) for n in out]
    for n in out:
        n.accepted = accept_weak and n.status == "weak"
        n.notes = explain.notes(n)
    return out


def _in_context(n: Naming, names: list[Naming], guess_one) -> Naming:
    """Guess a font that is not sure again, now knowing the sizes and
    families of the document's sure fonts (``candidates.Context``)."""
    if n.source != "guess" or n.status == "sure":
        return n
    sure = [o.cand for o in names if o is not n and o.cand is not None and o.status == "sure"]
    if not sure:
        return n
    m = guess_one(n.font, candidates.Context(tuple(sorted({c.size_pt for c in sure})),
                                             frozenset(candidates.family_of(c.name) for c in sure)))
    if m.status == n.status and (m.best and m.best.cand) == n.cand:
        return n
    reason = m.reason + "; weighed by the sizes and families of the document's sure fonts"
    if n.missing:
        reason = f"dvips named {n.missing}, but its TFM is not installed; guessed instead: {reason}"
    return Naming(n.font, "guess", m.status, m.best.cand if m.best else None, m, reason,
                  missing=n.missing)


ORDER = {"none": 0, "weak": 1, "keep": 2, "sure": 3}


def least_certain_first(names: list[Naming]) -> list[Naming]:
    return sorted(names, key=lambda n: (ORDER[n.status], n.margin, n.font.key))
