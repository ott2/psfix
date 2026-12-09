"""The fonts a bitmap font might be: TFMs from TeX's font tree, at magnifications.

The list is generated from the installed TeX fonts, not fixed, so that
fonts such as cmr17 at 20.74pt, Euler or blackboard bold are not missed
because nobody thought to list them.
"""

from __future__ import annotations

import fnmatch
import re
import functools
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import tfm as tfm_mod
from .tfm import TFM

# TeX's magsteps, as TeX itself writes them in DVI files (\magstephalf = 1095).
MAGSTEPS = (1.0, 1.095, 1.2, 1.44, 1.728, 2.074, 2.488)
# Other magnifications people used ("cmr10 at 11pt"); less likely a priori.
OTHER_MAGS = tuple(m / 10 for m in range(5, 31) if m not in (10, 12))

# Under $TEXMFDIST: the families old TeX documents were made with.
DEFAULT_DIRS = (
    "fonts/tfm/public/cm",
    "fonts/tfm/public/amsfonts",       # cmextra, symbols (msam, msbm), euler, cyrillic
    "fonts/tfm/public/latex-fonts",    # lasy, line, circle
    "fonts/tfm/public/knuth-lib",      # manfnt, logo
    "fonts/tfm/public/bbm",
    "fonts/tfm/public/stmaryrd",
    "fonts/tfm/public/rsfs",
)

# Prior cost of a magnification, in nats like the matcher's scores: the
# unmagnified font is likeliest, then the magsteps, then anything else.
PRIOR_MAG1 = 0.0
PRIOR_MAGSTEP = 1.0
PRIOR_OTHER = 2.5
PRIOR_FREE = 4.0       # a scale fitted to the document ("at 8.22pt")


# Families that make up nearly all of old TeX documents; others (cmtex,
# wncyr, icmmi, logo, ...) cost a little more, so that where two fonts
# draw the characters used identically, the common one is named.
COMMON_FAMILIES = frozenset("""
    cmr cmbx cmti cmsl cmtt cmmi cmsy cmex cmss cmssbx cmssi cmcsc cmbsy
    cmmib cmb cmbxsl cmbxti cmu cmitt cmsltt cmssdc cmssq cmssqi cmdunh
    cmfib cmff cmfi cmvtt cmtcsc lasy lasyb msam msbm
""".split())
PRIOR_RARE_FAMILY = 0.5

# A font outside the default directories (psfix.profile: chess, Greek,
# Devanagari, ec, ...).  Statistically: if about 1% of the fonts in old
# reports are such fonts, spread over ~5800 TFMs, against 99% over ~250
# default ones, each extended TFM is ln((0.99/250) / (0.01/5800)) = 7.7
# nats less likely than a default one.  Rounded down, since 1% is a guess.
PRIOR_EXTENDED = 7.0

# A size (design size x magnification, in points) that none of the
# document's sure fonts uses.  Documents come in sets of sizes (10pt
# text, 7pt and 5pt scripts, 8pt footnotes), shared across families.
# Measured on the corpus (eval23, Knuth's drafts left out): of the sure
# fonts of 1-3 characters, 84% are at a size another sure font in the
# same document uses; of their closest rivals, 20%.  So a candidate at an
# unused size is ln(0.84/0.20) + ln(0.80/0.16) = 3.0 nats less likely.
# Rounded down: the weak fonts, where it matters, are where the estimate
# is least tested.
PRIOR_OFF_CONTEXT = 2.5
CONTEXT_TOLERANCE = 0.003   # relative; 10.95pt and 10.9545pt are one size

# A family (the name without its size: cmbsy, euex) that none of the
# document's sure fonts uses.  Same corpus: of the sure fonts of 1-3
# characters whose closest rival is another family, 81% are of a family
# used elsewhere in the document; of the rivals, 21%: ln(0.81/0.21) +
# ln(0.79/0.19) = 2.8 nats.  Rounded down further than the size prior,
# because the two overlap (a font at a used size is often of a used
# family).
PRIOR_NEW_FAMILY = 2.0


def in_context(size_pt: float, sizes: tuple[float, ...]) -> bool:
    """Whether a size is among the document's sizes (always, if none known)."""
    return not sizes or any(abs(size_pt - s) <= CONTEXT_TOLERANCE * s for s in sizes)


def family_of(name: str) -> str:
    """cmbsy10 -> cmbsy, ecrb0600 -> ecrb, md-chb7v -> md-chb."""
    return re.sub(r"\d+[a-z]?$", "", name) or name


@dataclass(frozen=True)
class Context:
    """What the document's sure fonts say about the others: their sizes in
    points and their families.  Empty: nothing known, no prior."""
    sizes: tuple[float, ...] = ()
    families: frozenset[str] = frozenset()

    def off_size(self, size_pt: float) -> bool:
        return not in_context(size_pt, self.sizes)

    def off_family(self, name: str) -> bool:
        return bool(self.families) and family_of(name) not in self.families


def family(name: str) -> str:
    return name.rstrip("0123456789")


def family_prior(name: str) -> float:
    return 0.0 if family(name) in COMMON_FAMILIES else PRIOR_RARE_FAMILY


def mag_prior(mag: float) -> float:
    if mag == 1.0:
        return PRIOR_MAG1
    if mag in MAGSTEPS:
        return PRIOR_MAGSTEP
    return PRIOR_OTHER if mag in OTHER_MAGS else PRIOR_FREE


@dataclass(frozen=True)
class Candidate:
    tfm: TFM
    mag: float
    preferred: bool = False      # a magnification the user named as likeliest
    off_context: bool = field(default=False, compare=False)   # a size the document uses nowhere else
    new_family: bool = field(default=False, compare=False)    # a family the document uses nowhere else

    @property
    def name(self) -> str:
        return self.tfm.name

    @property
    def size_pt(self) -> float:
        return self.tfm.design_size * self.mag

    @property
    def prior(self) -> float:
        tier = PRIOR_EXTENDED if self.tfm.extended else family_prior(self.name)
        return ((0.0 if self.preferred else mag_prior(self.mag)) + tier
                + (PRIOR_OFF_CONTEXT if self.off_context else 0.0)
                + (PRIOR_NEW_FAMILY if self.new_family else 0.0))

    def __str__(self) -> str:
        return f"{self.name} @ {self.mag:g}X"


@functools.cache
def texmfdist() -> Path | None:
    try:
        out = subprocess.run(["kpsewhich", "-var-value=TEXMFDIST"],
                             capture_output=True, text=True, check=False).stdout.strip()
    except FileNotFoundError:
        return None
    return Path(out) if out else None


@functools.cache
def _all_tfm_files() -> dict[str, Path]:
    """Every TFM under $TEXMFDIST/fonts/tfm, by name (first found wins)."""
    root = texmfdist()
    found: dict[str, Path] = {}
    if root is None:
        return found
    for p in sorted((root / "fonts" / "tfm").rglob("*.tfm")):
        found.setdefault(p.stem, p)
    return found


def _dir_tfm_files(dirs: tuple[str, ...]) -> dict[str, Path]:
    root = texmfdist()
    found: dict[str, Path] = {}
    if root is None:
        return found
    for d in dirs:
        for p in sorted((root / d).rglob("*.tfm")):
            found.setdefault(p.stem, p)
    return found


@functools.cache
def _load(path: Path) -> TFM | None:
    try:
        return tfm_mod.read_tfm(path)
    except (OSError, tfm_mod.TFMError):
        return None


def tfm_set(include: tuple[str, ...] = (), exclude: tuple[str, ...] = (),
            dirs: tuple[str, ...] = DEFAULT_DIRS) -> list[TFM]:
    """TFMs in the default directories, plus names matching ``include``
    globs anywhere in the font tree, minus names matching ``exclude``."""
    files = dict(_dir_tfm_files(dirs))
    if include:
        for name, path in _all_tfm_files().items():
            if any(fnmatch.fnmatchcase(name, pat) for pat in include):
                files.setdefault(name, path)
    out = []
    for name in sorted(files):
        if any(fnmatch.fnmatchcase(name, pat) for pat in exclude):
            continue
        t = _load(files[name])
        if t is not None:
            out.append(t)
    return out


def extended_for(font, dpi: float, dvi_mag: int = 1000, core: list[TFM] = (),
                 exclude: tuple[str, ...] = ()) -> list[TFM]:
    """Fonts from the extended set (psfix.profile) whose widths could fit
    ``font``, other than those in ``core``; [] without a profile."""
    from . import profile                       # builds or reads the profile on first use
    p = profile.load()
    if p is None:
        return []
    skip = frozenset(t.name for t in core)
    names = p.shortlist([(g.code, g.dx) for g in font.glyphs.values()], dpi, dvi_mag, skip)
    return [p.tfm(n) for n in names if not any(fnmatch.fnmatchcase(n, x) for x in exclude)]


def all_mags() -> tuple[float, ...]:
    return MAGSTEPS + OTHER_MAGS


def find_tfms(pattern: str) -> list[TFM]:
    """TFMs whose names match a glob, anywhere in the font tree; an exact
    name is also looked up with kpsewhich (TEXMFHOME, TEXMFLOCAL)."""
    if not any(ch in pattern for ch in "*?["):
        t = tfm_mod.find_tfm(pattern)
        return [t] if t is not None else []
    out = []
    for name, path in sorted(_all_tfm_files().items()):
        if fnmatch.fnmatchcase(name, pattern):
            t = _load(path)
            if t is not None:
                out.append(t)
    return out


def snap_mag(mag: float, tolerance: float = 0.005) -> float:
    """A magnification within ``tolerance`` (relative) of a magstep, as the magstep."""
    for m in MAGSTEPS:
        if abs(mag / m - 1) <= tolerance:
            return m
    return round(mag, 4)
