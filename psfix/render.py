"""Render TeX fonts with Metafont, to compare glyph shapes.

Fonts are drawn in one generic mode, ``ljfour`` (600 dpi), magnified to
the resolution wanted.  The document's own printer mode is unknown and
does not need to be matched: the differences between modes are a few
pixels at the edges of strokes, much smaller than the difference
between, say, an upright and a slanted font.

GF files are cached, by default under ``$XDG_CACHE_HOME/psfix`` (or
``~/.cache/psfix``); ``PSFIX_CACHE`` overrides this.  A font Metafont
cannot draw (no source) is remembered as such.
"""

from __future__ import annotations

import functools
import os
import re
import subprocess
from pathlib import Path

from . import gf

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


def render(name: str, resolution: int, cache: Path | None = None) -> dict[int, gf.GFGlyph] | None:
    """The font's glyphs at ``resolution`` dpi, or None if Metafont can't draw it."""
    path = gf_path(name, resolution, cache)
    failed = path.with_suffix(path.suffix + ".failed")
    if not path.exists():
        if failed.exists():
            return None
        made = run_mf(name, resolution, path.parent)
        if made is None:
            failed.parent.mkdir(parents=True, exist_ok=True)
            failed.write_text("Metafont could not draw this font\n")
            return None
        for leftover in (path.parent / f"{name}.log", path.parent / f"{name}.tfm"):
            leftover.unlink(missing_ok=True)
    return _load(path)
