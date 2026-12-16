"""Name every bitmap font in a dvips file.

For each font, in order:

1. an entry in the mapping files (``[fonts]``) wins;
2. else dvips's own ``%DVIPSBitmapFont`` comment, with the magnification
   snapped to a magstep when within 0.5%;
3. else the matcher: metrics (``psfix.match``), then shapes
   (``psfix.shape``).

Fonts named with good evidence are substituted: those given in a map
or comment, and guesses judged "sure".  For weak guesses, the default
(``choose``) aims at a useful document with few unusual fonts (Andras,
16 Dec 2026):

- a weak font is replaced when a *common* font draws its characters
  (shapes within ``shape.POOR_SHAPE``) and fits nearly as well as the
  best (within the sure margin): the best if it is common, else the best
  common one;
- it stays a bitmap when no candidate's shapes fit (a replacement would
  print other characters), or when only unusual fonts fit;
- common means in the set psfix searches by default (the default
  directories, and the mapping's ``include`` patterns), or of a family
  the document's sure fonts use; unusual means only in the extended set
  (Devanagari, chess, Polish or Concrete Computer Modern, ...).

A sure font whose name is unusual is renamed to a common look-alike at
the same size, if there is one.  ``accept_weak`` replaces every weak
font by its best guess instead; ``sure_only`` keeps them all.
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
    accepted: bool = False      # a weak guess to be substituted (``choose``, or the user)
    choice: str = ""            # for a weak font: what is done with it, and why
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
               use_comments: bool = True, extended: bool = True,
               sure_only: bool = False) -> list[Naming]:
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
    out = _fewer_fonts(out)
    out = choose(out, accept_weak=accept_weak, sure_only=sure_only)
    for n in out:
        n.notes = explain.notes(n)
    return out


def is_common(cand: Candidate, used_families: frozenset[str] | set[str] = frozenset()) -> bool:
    """Whether a font is in the default candidate set, or of a family the
    document already uses: see the module docstring."""
    return not cand.tfm.extended or candidates.family_of(cand.name) in used_families


def has_type1(name: str) -> bool:
    from . import render
    return name in render.font_map()


def choose(names: list[Naming], *, accept_weak: bool = False,
           sure_only: bool = False) -> list[Naming]:
    """Decide, for each weak font, whether it is substituted and by what
    (``Naming.accepted``, ``Naming.choice``); rename sure fonts with an
    unusual name to a common look-alike.  See the module docstring."""
    families = [candidates.family_of(n.cand.name) if n.status == "sure" and n.cand is not None
                else None for n in names]
    out = []
    for i, n in enumerate(names):
        # Families the document's other sure fonts use.
        used = frozenset(f for j, f in enumerate(families) if f is not None and j != i)
        m = n.match
        if n.status == "sure" and n.source == "guess" and m is not None and n.cand is not None \
                and not is_common(n.cand, used):
            alt = [s for s in m.alike if is_common(s.cand, used) and has_type1(s.cand.name)
                   and abs(s.cand.size_pt / n.cand.size_pt - 1) <= REUSE_SIZE_TOLERANCE]
            if alt:
                a = min(alt, key=Scored.key)
                n = Naming(n.font, n.source, n.status, a.cand, m,
                           f"{n.reason}; named {a.cand} rather than {n.cand}, which draws the same: "
                           f"a common font", missing=n.missing)
        if n.status == "weak" and n.cand is not None:
            n = _choose_weak(n, used, accept_weak, sure_only)
        out.append(n)
    return out


def _choose_weak(n: Naming, used, accept_weak: bool, sure_only: bool) -> Naming:
    if sure_only:
        n.choice = "kept: weak (--sure-only)"
        return n
    if accept_weak:
        n.accepted, n.choice = True, "replaced by the best guess (--accept-weak)"
        return n
    m = n.match
    if m is None or m.best is None:
        n.choice = "kept: weak"
        return n
    best = m.best
    lim = best.total + match.SURE_MARGIN
    pool = {str(s.cand): s for s in [best] + m.ranked + m.alike
            if s.rendered and s.fit is not None and s.fit <= shape.POOR_SHAPE and s.total < lim}
    if not pool:
        why = (f"no candidate's shapes fit (best r {best.fit:.2f})" if best.fit is not None
               else "its shapes could not be checked")
        n.choice = f"kept: {why}"
        return n
    common = [s for s in pool.values() if is_common(s.cand, used)]
    if not common:
        n.choice = f"kept: only unusual fonts fit ({', '.join(sorted(pool)[:3])})"
        return n
    usable = [s for s in common if has_type1(s.cand.name)] or common
    pick = min(usable, key=Scored.key)
    n.accepted = True
    if pick.cand == n.cand:
        n.choice = "replaced: the best guess is a common font that draws the characters"
        return n
    n = Naming(n.font, n.source, n.status, pick.cand, m, n.reason, accepted=True,
               missing=n.missing,
               choice=f"replaced by {pick.cand}, a common font that fits nearly as well as {n.cand}")
    return n


# A renamed font must keep its size: look-alikes are judged at the
# document's resolution, but the PDF draws the vector font at its size,
# and cmsy7 at 1.095X for cmsy8 would print 4% smaller.  cmsy9 at 1.095X
# and cmsy10 are 1.5% apart.
REUSE_SIZE_TOLERANCE = 0.02


def reuse(m: Match, used: set[str] | frozenset[str]):
    """A look-alike of the best candidate, at the same size, whose TFM the
    document already uses, when the best's TFM is not used: the same
    output with one font fewer in the PDF (Andras: all else equal, prefer
    cmr10 at 0.9X to adding cmr9).  None if there is no such look-alike.

    Only among look-alikes, not as a prior: measured on the corpus, a
    font of 1-3 characters reuses a TFM of the document in 21% of cases,
    its closest rival in 15% (about 0.4 nats), so as evidence of which
    font was used it is weak and often points the wrong way.
    """
    if m.best is None or m.best.cand.name in used:
        return None
    size = m.best.cand.size_pt
    fitted = candidates.mag_prior(m.best.cand.mag) >= candidates.PRIOR_FREE
    alt = [s for s in m.alike if s.cand.name in used
           and abs(s.cand.size_pt / size - 1) <= REUSE_SIZE_TOLERANCE
           # not to a fitted scale (lasy10 at 0.8142X for lasy8)
           and (fitted or candidates.mag_prior(s.cand.mag) < candidates.PRIOR_FREE)]
    return min(alt, key=lambda s: s.key()) if alt else None


def fewer_fonts(fonts: list[tuple[BitmapFont, Match | None, str | None, bool]]) -> list:
    """For each (font, its match or None, its TFM name or None, whether it
    will be substituted), the look-alike to name it by instead (``reuse``),
    or None.  Fonts are taken smallest first, each seeing the renames before
    it, so that two fonts never swap names (purelyFunctional: cmtt9 and
    cmtt10 at 9pt and 11pt), and a large font's well-evidenced name is the
    one a small font adopts.
    """
    names = [name for _, _, name, _ in fonts]
    out: list = [None] * len(fonts)
    for i in sorted(range(len(fonts)), key=lambda i: (len(fonts[i][0].glyphs), i)):
        m = fonts[i][1]
        if m is None:
            continue
        used = {names[j] for j, (_, _, _, sub) in enumerate(fonts) if j != i and sub and names[j]}
        alt = reuse(m, used)
        if alt is not None:
            out[i], names[i] = alt, alt.cand.name
    return out


def _fewer_fonts(names: list[Naming]) -> list[Naming]:
    alts = fewer_fonts([(n.font, n.match if n.source == "guess" else None,
                         n.cand.name if n.cand else None, n.substitute) for n in names])
    out = []
    for n, alt in zip(names, alts):
        if alt is not None:
            reason = (f"{n.reason.replace(f'; {alt.cand} looks the same', '')}; "
                      f"named {alt.cand} rather than {n.cand}, which draws the "
                      f"same: the document already uses {alt.cand.name}")
            n = Naming(n.font, n.source, n.status, alt.cand, n.match, reason, missing=n.missing)
        out.append(n)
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
