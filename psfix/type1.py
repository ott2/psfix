"""Render Type 1 fonts with Ghostscript, for fonts Metafont cannot draw.

Some TeX fonts ship only as Type 1 (in TeX Live as installed here, the
Euler fonts have no Metafont sources).  Without a rendering, such a
candidate's shape is unknown, and an unknown rival keeps every font it
competes with unsure.  This module draws each glyph of the ``.pfb`` at
the wanted resolution, one page per glyph, with Ghostscript under
``-dSAFER``.  The program is generated here: it holds the font (a trusted
TeX Live file, converted to PFA) and ``show``s one character per page.

Ghostscript's rasteriser is not Metafont's, so a rendering of the true
font is not pixel-identical to the original; it is close (a few pixels
at the edges), which is all the comparison needs.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .bitmap import Image
from .gf import GFGlyph

TIMEOUT = 120
_ENCODING = re.compile(rb"dup\s+(\d+)\s*/([^\s/\[\]{}()<>]+)\s+put")
_BBOX = re.compile(rb"/FontBBox\s*[{\[]\s*(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s*[}\]]")
_FONTNAME = re.compile(rb"/FontName\s*/([^\s/\[\]{}()<>]+)")


class Type1Error(Exception):
    pass


def pfb_to_pfa(data: bytes) -> bytes:
    """A PFB file (binary segments) as PFA text; PFA input is returned as it is."""
    if not data.startswith(b"\x80"):
        return data
    out, pos = [], 0
    while pos + 2 <= len(data):
        if data[pos] != 0x80:
            raise Type1Error("bad PFB segment marker")
        kind = data[pos + 1]
        if kind == 3:
            break
        if pos + 6 > len(data):
            raise Type1Error("truncated PFB segment header")
        n = int.from_bytes(data[pos + 2:pos + 6], "little")
        seg = data[pos + 6:pos + 6 + n]
        if len(seg) != n:
            raise Type1Error("truncated PFB segment")
        if kind == 1:
            out.append(seg.replace(b"\r\n", b"\n").replace(b"\r", b"\n"))
        elif kind == 2:
            hx = seg.hex().encode()
            out.append(b"\n" + b"\n".join(hx[i:i + 64] for i in range(0, len(hx), 64)) + b"\n")
        else:
            raise Type1Error(f"unknown PFB segment type {kind}")
        pos += 6 + n
    return b"".join(out)


def glyph_names(pfa: bytes) -> dict[int, str]:
    """Code -> glyph name, from the font's built-in encoding."""
    clear = pfa.split(b"eexec", 1)[0]
    return {int(c): g.decode("latin-1") for c, g in _ENCODING.findall(clear)
            if g != b".notdef" and int(c) < 256}


def font_info(pfa: bytes) -> tuple[str, tuple[float, float, float, float], list[int]]:
    """(FontName, FontBBox, codes with a glyph) from the font's clear-text part."""
    clear = pfa.split(b"eexec", 1)[0]
    name = _FONTNAME.search(clear)
    box = _BBOX.search(clear)
    if not name or not box:
        raise Type1Error("no FontName or FontBBox")
    codes = sorted({int(c) for c, g in _ENCODING.findall(clear) if g != b".notdef" and int(c) < 256})
    return name.group(1).decode("ascii"), tuple(float(v) for v in box.groups()), codes


def program(pfa: bytes, size_bp: float, resolution: int) -> tuple[bytes, list[int], tuple[int, int, int, int]]:
    """The PostScript that draws each glyph on its own page.

    Returns (program, codes in page order, (width, height, x, y)): the page
    size in pixels and the origin's pixel position from the bottom left.
    """
    name, (llx, lly, urx, ury), codes = font_info(pfa)
    if not codes:
        raise Type1Error("font has no encoded glyphs")
    px = size_bp * resolution / 72 / 1000          # pixels per glyph unit
    margin = 2
    x, y = int(-llx * px) + margin, int(-lly * px) + margin
    w, h = int(urx * px) + x + margin, int(ury * px) + y + margin
    pt = 72 / resolution
    lines = [b"%!PS", pfa,
             f"/{name} findfont {size_bp:.5f} scalefont setfont".encode(),
             f"<< /PageSize [{w * pt:.5f} {h * pt:.5f}] >> setpagedevice".encode(),
             f"/g {{ {x * pt:.5f} {y * pt:.5f} moveto ( ) dup 0 4 -1 roll put show showpage }} def".encode()]
    lines += [f"{c} g".encode() for c in codes]
    return b"\n".join(lines) + b"\n", codes, (w, h, x, y)


def parse_pbm(data: bytes) -> list[Image]:
    """The pages of concatenated raw PBM (P4) images."""
    images, pos = [], 0
    while pos < len(data):
        fields: list[bytes] = []
        if data[pos:pos + 2] != b"P4":
            raise Type1Error("not a raw PBM page")
        pos += 2
        while len(fields) < 2:
            while pos < len(data) and data[pos:pos + 1].isspace():
                pos += 1
            if data[pos:pos + 1] == b"#":
                pos = data.index(b"\n", pos) + 1
                continue
            end = pos
            while end < len(data) and data[end:end + 1].isdigit():
                end += 1
            if end == pos:
                raise Type1Error("bad PBM header")
            fields.append(data[pos:end])
            pos = end
        pos += 1                                     # one whitespace byte
        w, h = int(fields[0]), int(fields[1])
        stride = (w + 7) // 8
        body = data[pos:pos + stride * h]
        if len(body) != stride * h:
            raise Type1Error("truncated PBM page")
        pad = stride * 8 - w
        rows = tuple(int.from_bytes(body[i * stride:(i + 1) * stride], "big") >> pad for i in range(h))
        images.append(Image(w, h, rows))
        pos += stride * h
    return images


def glyphs_from_pages(pages: list[Image], codes: list[int], origin: tuple[int, int]) -> dict[int, GFGlyph]:
    """Crop each page to its ink; offsets as in GF (hoff right, voff up, to the reference point)."""
    if len(pages) != len(codes):
        raise Type1Error(f"{len(pages)} pages for {len(codes)} glyphs")
    out = {}
    for code, page in zip(codes, pages):
        box = page.ink_box()
        x, y = origin
        if box is None:
            out[code] = GFGlyph(code, Image(0, 0, ()), 0, 0)
            continue
        base = page.height - y                       # baseline row from the top
        out[code] = GFGlyph(code, page.crop(), x - box[0], base - box[1])
    return out


def run_gs(prog: bytes, resolution: int, out: Path) -> bytes | None:
    cmd = ["gs", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dQUIET", "-sDEVICE=pbmraw",
           f"-r{resolution}", f"-sOutputFile={out}", "-"]
    try:
        subprocess.run(cmd, input=prog, capture_output=True, timeout=TIMEOUT, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    try:
        return out.read_bytes()
    except OSError:
        return None
    finally:
        out.unlink(missing_ok=True)


def render(pfb: Path, design_pt: float, resolution: int, workdir: Path) -> dict[int, GFGlyph] | None:
    """The glyphs of a Type 1 font at ``design_pt`` (TeX points) and ``resolution`` dpi."""
    try:
        pfa = pfb_to_pfa(pfb.read_bytes())
        prog, codes, (_, _, x, y) = program(pfa, design_pt * 72 / 72.27, resolution)
        workdir.mkdir(parents=True, exist_ok=True)
        data = run_gs(prog, resolution, workdir / f"{pfb.stem}.{resolution}.pbm")
        if data is None:
            return None
        return glyphs_from_pages(parse_pbm(data), codes, (x, y))
    except (OSError, Type1Error):
        return None


def parse_map(text: str) -> dict[str, str]:
    """TFM name -> Type 1 font file, from a pdfTeX/dvips font map.

    Only plain entries (no re-encoding or other PostScript): those are
    what TeX's own bitmap fonts correspond to.  Several TFMs may share one
    file; TeX Live draws Euler at 6pt and 8pt from ``eurm7.pfb``.
    """
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line[0] in "%#*;" or '"' in line:
            continue
        fields = line.split()
        files = [f.lstrip("<[") for f in fields[1:] if f.startswith("<")]
        files = [f for f in files if f.lower().endswith((".pfb", ".pfa"))]
        if files and fields[0] not in out:
            out[fields[0]] = files[0]
    return out


def dumps(glyphs: dict[int, GFGlyph]) -> str:
    """A compact text form for the cache: one glyph per line."""
    return "".join(f"{g.code} {g.hoff} {g.voff} {g.image.width} {g.image.height} "
                   + " ".join(format(r, "x") for r in g.image.rows) + "\n"
                   for g in sorted(glyphs.values(), key=lambda g: g.code))


def loads(text: str) -> dict[int, GFGlyph]:
    out = {}
    for line in text.splitlines():
        f = line.split()
        code, hoff, voff, w, h = map(int, f[:5])
        out[code] = GFGlyph(code, Image(w, h, tuple(int(r, 16) for r in f[5:])), hoff, voff)
    return out
