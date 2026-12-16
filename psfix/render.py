"""Render TeX fonts with Metafont, to compare glyph shapes.

Fonts are drawn in one generic mode, ``ljfour`` (600 dpi), magnified to
the resolution wanted.  The document's own printer mode is unknown and
does not need to be matched: the differences between modes are a few
pixels at the edges of strokes, much smaller than the difference
between, say, an upright and a slanted font.

GF files are cached, by default under ``$XDG_CACHE_HOME/psfix`` (or
``~/.cache/psfix``); ``PSFIX_CACHE`` overrides this.  A font Metafont
cannot draw (no source) is remembered as such.

A font without Metafont sources is drawn from its Type 1 file with
Ghostscript instead (``psfix.type1``), when the caller gives its design
size.
"""

from __future__ import annotations

import functools
import os
import re
import subprocess
from pathlib import Path

from . import gf, type1

MODE = "ljfour"
MODE_DPI = 600
TIMEOUT = 120
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]+$")


def cache_dir() -> Path:
    if os.environ.get("PSFIX_CACHE"):
        return Path(os.environ["PSFIX_CACHE"])
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "psfix"


def gf_path(name: str, resolution: int, cache: Path | None = None) -> Path:
    return (cache or cache_dir()) / "gf" / MODE / f"{name}.{resolution}gf"


def run_mf(name: str, resolution: int, workdir: Path) -> Path | None:
    """Run Metafont for one font at one resolution in ``workdir``; the GF file, or None."""
    if not _SAFE_NAME.match(name):
        raise ValueError(f"not a font name: {name!r}")
    workdir.mkdir(parents=True, exist_ok=True)
    cmd = ["mf", f"\\mode={MODE}; mag={resolution}/{MODE_DPI}; nonstopmode; batchmode; input {name}"]
    try:
        subprocess.run(cmd, cwd=workdir, capture_output=True, timeout=TIMEOUT, check=False,
                       env={**os.environ, "MKTEXMF": "0"})
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    out = workdir / f"{name}.{resolution}gf"
    return out if out.exists() else None


@functools.lru_cache(maxsize=256)
def _load(path: Path) -> dict[int, gf.GFGlyph] | None:
    try:
        return gf.parse(path.read_bytes())
    except (OSError, gf.GFError):
        return None


def render(name: str, resolution: int, cache: Path | None = None,
           design_pt: float | None = None) -> dict[int, gf.GFGlyph] | None:
    """The font's glyphs at ``resolution`` dpi, or None if neither Metafont nor
    (given ``design_pt``) Ghostscript can draw it."""
    path = gf_path(name, resolution, cache)
    failed = path.with_suffix(path.suffix + ".failed")
    if not path.exists():
        if failed.exists():
            return render_type1(name, resolution, cache, design_pt) if design_pt else None
        made = run_mf(name, resolution, path.parent)
        if made is None:
            failed.parent.mkdir(parents=True, exist_ok=True)
            failed.write_text("Metafont could not draw this font\n")
            return render_type1(name, resolution, cache, design_pt) if design_pt else None
        for leftover in (path.parent / f"{name}.log", path.parent / f"{name}.tfm"):
            leftover.unlink(missing_ok=True)
    return _load(path)


def t1_path(name: str, resolution: int, cache: Path | None = None) -> Path:
    return (cache or cache_dir()) / "type1" / f"{name}.{resolution}.txt"


def _kpsewhich(filename: str) -> Path | None:
    try:
        r = subprocess.run(["kpsewhich", filename], capture_output=True, text=True,
                           timeout=30, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    out = r.stdout.strip()
    return Path(out) if out else None


@functools.lru_cache(maxsize=1)
def font_map() -> dict[str, str]:
    """TeX Live's pdftex.map, as TFM name -> Type 1 file ({} if not found)."""
    path = _kpsewhich("pdftex.map")
    try:
        return type1.parse_map(path.read_text(encoding="latin-1")) if path else {}
    except OSError:
        return {}


@functools.lru_cache(maxsize=512)
def glyph_names(name: str) -> dict[int, str] | None:
    """Code -> glyph name in the Type 1 version of TFM ``name`` (as pdfTeX's
    map gives it), or None if there is none or it has no explicit encoding."""
    if name not in font_map():
        return None
    pfb = find_pfb(name)
    if pfb is None:
        return None
    try:
        names = type1.glyph_names(type1.pfb_to_pfa(pfb.read_bytes()))
    except (OSError, type1.Type1Error):
        return None
    return names or None


def find_pfb(name: str) -> Path | None:
    """The Type 1 file pdfTeX would use for TFM ``name``, else ``name.pfb``."""
    if not _SAFE_NAME.match(name):
        raise ValueError(f"not a font name: {name!r}")
    mapped = font_map().get(name)
    if mapped and re.match(r"^[A-Za-z0-9_.-]+$", mapped):
        found = _kpsewhich(mapped)
        if found:
            return found
    return _kpsewhich(f"{name}.pfb")


@functools.lru_cache(maxsize=256)
def _load_type1(path: Path) -> dict[int, gf.GFGlyph] | None:
    try:
        return type1.loads(path.read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def render_type1(name: str, resolution: int, cache: Path | None, design_pt: float) -> dict[int, gf.GFGlyph] | None:
    """The font drawn from its Type 1 file by Ghostscript (cached), or None."""
    path = t1_path(name, resolution, cache)
    failed = path.with_suffix(".failed")
    if not path.exists():
        if failed.exists():
            return None
        pfb = find_pfb(name)
        glyphs = type1.render(pfb, design_pt, resolution, path.parent) if pfb else None
        path.parent.mkdir(parents=True, exist_ok=True)
        if not glyphs:
            failed.write_text("no Type 1 font, or Ghostscript could not draw it\n")
            return None
        path.write_text(type1.dumps(glyphs), encoding="ascii")
    return _load_type1(path)
