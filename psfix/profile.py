"""A compact profile of every TFM that could have been a dvips bitmap font.

dvips made its bitmap fonts with Metafont, so a font in an old document
is one with a Metafont source; a font is only worth naming if it has an
``.mf`` file or a Type 1 file the PDF can use (``pdftex.map``).  In TeX
Live 2026 that is about 6000 of its 79000 TFMs.  Reading 6000 TFMs for
every run would be slow, so their metrics are kept in one file in the
cache, built from TeX Live's file lists (``ls-R``) and rebuilt when they
change.

For one document font, ``shortlist`` finds the profiles worth scoring
without scoring them:

1. the font must have every character code the document uses (a bitmask
   test);
2. the widest glyph's escapement fixes a scale; the other glyphs'
   escapements must agree with it to about a pixel, allowing for the
   uncertainty of that scale.

Only fonts that pass go to the matcher (``psfix.match``).
"""

from __future__ import annotations

import functools
import gzip
import json
import os
import subprocess
from array import array
from dataclasses import dataclass
from pathlib import Path

from . import tfm as tfm_mod
from .tfm import TFM

VERSION = 1
MIN_MAG, MAX_MAG = 0.25, 8.0        # scales outside this are not plausible
SLACK_PX = 1.5                      # escapement tolerance in the shortlist
_TREES = ("TEXMFDIST", "TEXMFLOCAL")


@dataclass(frozen=True)
class Entry:
    name: str
    design_size: float
    checksum: int
    mask: int                  # bit c set if character c exists
    index: int                 # position in the profile's arrays


class Profile:
    def __init__(self, entries: list[Entry], widths: array, heights: array, depths: array):
        self.entries = entries
        self._w, self._h, self._d = widths, heights, depths
        self._by_name = {e.name: e for e in entries}

    def __len__(self) -> int:
        return len(self.entries)

    def __contains__(self, name: str) -> bool:
        return name in self._by_name

    def width(self, e: Entry, code: int) -> float:
        return self._w[e.index * 256 + code]

    @functools.cache
    def tfm(self, name: str) -> TFM:
        e = self._by_name[name]
        base = e.index * 256
        codes = [c for c in range(256) if e.mask >> c & 1]
        return TFM(e.name, e.checksum, e.design_size,
                   {c: self._w[base + c] for c in codes},
                   {c: self._h[base + c] for c in codes},
                   {c: self._d[base + c] for c in codes}, extended=True)

    def shortlist(self, glyphs: list[tuple[int, int]], dpi: float, dvi_mag: int = 1000,
                  skip: frozenset[str] = frozenset()) -> list[str]:
        """Names of fonts whose widths could give these (code, escapement) pairs."""
        glyphs = [(c, dx) for c, dx in glyphs if 0 <= c < 256]
        if not glyphs:
            return []
        need = 0
        for c, _ in glyphs:
            need |= 1 << c
        key_code, key_dx = max(glyphs, key=lambda g: abs(g[1]))
        if key_dx == 0:
            return []
        allowed = 1 + len(glyphs) // 10
        px_per_pt = dpi * dvi_mag / 1000 / 72.27
        out = []
        for e in self.entries:
            if e.mask & need != need or e.name in skip:
                continue
            w = self.width(e, key_code)
            if w == 0:
                continue
            ppu = key_dx / w                       # pixels per design unit, as the key glyph says
            mag = ppu / (px_per_pt * e.design_size)
            if not MIN_MAG <= mag <= MAX_MAG:
                continue
            rel = 0.5 / abs(key_dx)                # relative uncertainty of that scale
            misses = 0
            for c, dx in glyphs:
                pred = self.width(e, c) * ppu
                if abs(pred - dx) > SLACK_PX + abs(pred) * rel:
                    misses += 1
                    if misses > allowed:
                        break
            else:
                out.append(e.name)
        return out


# ---- building -------------------------------------------------------------

def _kpse_var(name: str) -> Path | None:
    try:
        out = subprocess.run(["kpsewhich", f"-var-value={name}"], capture_output=True,
                             text=True, timeout=30, check=False).stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    return Path(out) if out else None


def read_ls_r(root: Path) -> dict[str, dict[str, Path]]:
    """extension -> {stem: path} for the files listed in ``root/ls-R`` (first wins)."""
    files: dict[str, dict[str, Path]] = {}
    try:
        text = (root / "ls-R").read_text(encoding="latin-1")
    except OSError:
        return files
    cur = root
    for line in text.splitlines():
        if line.endswith(":"):
            cur = root / line[:-1]
        elif "." in line and not line.startswith("%"):
            stem, ext = line.rsplit(".", 1)
            files.setdefault(ext, {}).setdefault(stem, cur / line)
    return files


def universe(trees: list[dict[str, dict[str, Path]]], font_map: dict[str, str]) -> dict[str, Path]:
    """TFMs (under fonts/tfm) that have a Metafont source or a Type 1 in the map."""
    tfms: dict[str, Path] = {}
    mf: set[str] = set()
    for files in trees:
        for stem, path in files.get("tfm", {}).items():
            if "/fonts/tfm/" in path.as_posix():
                tfms.setdefault(stem, path)
        mf |= files.get("mf", {}).keys()
    return {n: p for n, p in sorted(tfms.items()) if n in mf or n in font_map}


def build(paths: dict[str, Path]) -> Profile:
    entries: list[Entry] = []
    widths, heights, depths = array("f"), array("f"), array("f")
    for name, path in sorted(paths.items()):
        try:
            t = tfm_mod.parse_tfm(path.read_bytes(), name)
        except (OSError, tfm_mod.TFMError):
            continue
        mask = 0
        w, h, d = [0.0] * 256, [0.0] * 256, [0.0] * 256
        for c, v in t.widths.items():
            mask |= 1 << c
            w[c], h[c], d[c] = v, t.heights.get(c, 0.0), t.depths.get(c, 0.0)
        entries.append(Entry(name, t.design_size, t.checksum, mask, len(entries)))
        widths.extend(w), heights.extend(h), depths.extend(d)
    return Profile(entries, widths, heights, depths)


def dumps(p: Profile, stamp: str) -> bytes:
    head = json.dumps({"version": VERSION, "stamp": stamp,
                       "fonts": [[e.name, e.design_size, e.checksum, format(e.mask, "x")]
                                 for e in p.entries]}).encode()
    return gzip.compress(head + b"\n" + p._w.tobytes() + p._h.tobytes() + p._d.tobytes(), 6)


def loads(data: bytes) -> tuple[Profile, str]:
    raw = gzip.decompress(data)
    nl = raw.index(b"\n")
    head = json.loads(raw[:nl])
    if head.get("version") != VERSION:
        raise ValueError("profile version")
    entries = [Entry(n, ds, ck, int(m, 16), i) for i, (n, ds, ck, m) in enumerate(head["fonts"])]
    arrays = []
    size = len(entries) * 256 * 4
    for k in range(3):
        a = array("f")
        a.frombytes(raw[nl + 1 + k * size:nl + 1 + (k + 1) * size])
        if len(a) != len(entries) * 256:
            raise ValueError("profile truncated")
        arrays.append(a)
    return Profile(entries, *arrays), head["stamp"]


def _stamp(roots: list[Path], map_path: Path | None) -> str:
    parts = [f"v{VERSION}"]
    for p in [r / "ls-R" for r in roots] + ([map_path] if map_path else []):
        try:
            st = os.stat(p)
            parts.append(f"{p}:{st.st_size}:{int(st.st_mtime)}")
        except OSError:
            parts.append(f"{p}:-")
    return "|".join(parts)


@functools.cache
def load(cache: Path | None = None) -> Profile | None:
    """The profile for the installed TeX Live, from the cache or built now."""
    from . import render                                # the font map and cache location
    roots = [r for r in (_kpse_var(v) for v in _TREES) if r is not None and (r / "ls-R").exists()]
    if not roots:
        return None
    map_path = render._kpsewhich("pdftex.map")
    stamp = _stamp(roots, map_path)
    path = (cache or render.cache_dir()) / "profile" / "tfm-profile.gz"
    try:
        p, old = loads(path.read_bytes())
        if old == stamp:
            return p
    except (OSError, ValueError, EOFError):
        pass
    p = build(universe([read_ls_r(r) for r in roots], render.font_map()))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(dumps(p, stamp))
    tmp.replace(path)
    return p
