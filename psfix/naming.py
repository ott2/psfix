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
from dataclasses import dataclass
from pathlib import Path

from . import candidates, match, shape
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


def name_fonts(dvi: DvipsFile, mapping: Mapping | None = None, *, shapes: bool = True,
               cache: Path | None = None, accept_weak: bool = False,
               use_comments: bool = True) -> list[Naming]:
    mapping = mapping or Mapping()
    tfms = None
    out = []
    for font in dvi.fonts:
        spec = mapping.fonts.get(font.key)
        if spec is not None:
            n = _from_spec(font, dvi, spec, mapping, shapes, cache)
        elif font.comment and use_comments:
            n = _from_comment(font)
        else:
            if tfms is None:
                tfms = candidates.tfm_set(mapping.include, mapping.exclude)
            m = match.match_font(font, tfms, dvi.resolution[0], dvi.mag, prefer=mapping.magnifications)
            if shapes:
                m = shape.refine(m, dvi.compressed, dvi.resolution[0], dvi.mag, cache)
            n = Naming(font, "guess", m.status, m.best.cand if m.best else None, m, m.reason)
        n.accepted = accept_weak and n.status == "weak"
        out.append(n)
    return out


ORDER = {"none": 0, "weak": 1, "keep": 2, "sure": 3}


def least_certain_first(names: list[Naming]) -> list[Naming]:
    return sorted(names, key=lambda n: (ORDER[n.status], n.margin, n.font.key))
