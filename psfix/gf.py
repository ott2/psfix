"""Read Metafont's generic font (GF) files: the glyph images Metafont draws.

Written from the format as documented in Knuth's GFtype.  Only the
character images are read; the postamble is skipped.

Coordinates: a character occupies columns min_m..max_m and rows
min_n..max_n, with the reference point at (0, 0) and n increasing
upwards.  Painting starts at the top row, max_n.
"""

from __future__ import annotations

from dataclasses import dataclass

from .bitmap import Image

PRE, POST = 247, 248
BOC, BOC1, EOC = 67, 68, 69
PAINT1, SKIP0, NEW_ROW_0 = 64, 70, 74
XXX1, YYY, NO_OP, CHAR_LOC, CHAR_LOC0 = 239, 243, 244, 245, 246


class GFError(ValueError):
    """The GF file could not be read."""


@dataclass(frozen=True)
class GFGlyph:
    code: int
    image: Image
    hoff: int        # pixels from the left edge to the reference point
    voff: int        # rows above the baseline


def _uint(data: bytes, pos: int, n: int) -> int:
    if pos + n > len(data):
        raise GFError("GF file ends early")
    return int.from_bytes(data[pos:pos + n], "big")


def _sint(data: bytes, pos: int, n: int) -> int:
    if pos + n > len(data):
        raise GFError("GF file ends early")
    return int.from_bytes(data[pos:pos + n], "big", signed=True)


def parse(data: bytes) -> dict[int, GFGlyph]:
    """Character code (mod 256) -> glyph."""
    if len(data) < 3 or data[0] != PRE:
        raise GFError("not a GF file")
    pos = 3 + data[2]
    glyphs: dict[int, GFGlyph] = {}
    while pos < len(data):
        op = data[pos]
        pos += 1
        if op == POST:
            break
        if op == NO_OP:
            continue
        if XXX1 <= op <= XXX1 + 3:
            n = 1 << (op - XXX1)
            pos += n + _uint(data, pos, n)
            continue
        if op == YYY:
            pos += 4
            continue
        if op == BOC:
            code = _sint(data, pos, 4)
            min_m, max_m = _sint(data, pos + 8, 4), _sint(data, pos + 12, 4)
            min_n, max_n = _sint(data, pos + 16, 4), _sint(data, pos + 20, 4)
            pos += 24
        elif op == BOC1:
            code = data[pos]
            del_m, max_m, del_n, max_n = data[pos + 1:pos + 5]
            min_m, min_n = max_m - del_m, max_n - del_n
            pos += 5
        else:
            raise GFError(f"unexpected GF opcode {op} between characters")
        width, height = max_m - min_m + 1, max_n - min_n + 1
        if width < 0 or height < 0:
            raise GFError(f"character {code}: bad bounding box")
        rows = [0] * max(height, 0)
        m, row, black = min_m, 0, False
        while True:
            if pos >= len(data):
                raise GFError(f"character {code}: no end")
            op = data[pos]
            pos += 1
            if op < PAINT1 or PAINT1 <= op <= PAINT1 + 2:
                if op < PAINT1:
                    d = op
                else:
                    n = op - PAINT1 + 1
                    d = _uint(data, pos, n)
                    pos += n
                if black and d:
                    if not (0 <= row < height and min_m <= m and m + d - 1 <= max_m):
                        raise GFError(f"character {code}: paints outside its box")
                    first = m - min_m
                    rows[row] |= ((1 << d) - 1) << (width - first - d)
                m += d
                black = not black
            elif op == EOC:
                break
            elif SKIP0 <= op <= SKIP0 + 3:
                skip = 0
                if op > SKIP0:
                    n = 1 << (op - SKIP0 - 1) if op < SKIP0 + 3 else 3
                    skip = _uint(data, pos, n)
                    pos += n
                row += skip + 1
                m, black = min_m, False
            elif NEW_ROW_0 <= op <= NEW_ROW_0 + 164:
                row += 1
                m, black = min_m + op - NEW_ROW_0, True
            elif XXX1 <= op <= XXX1 + 3:
                n = 1 << (op - XXX1)
                pos += n + _uint(data, pos, n)
            elif op == YYY:
                pos += 4
            elif op == NO_OP:
                pass
            else:
                raise GFError(f"character {code}: unexpected opcode {op}")
        glyphs[code % 256] = GFGlyph(code % 256, Image(width, height, tuple(rows)),
                                     hoff=-min_m, voff=max_n + 1)
    return glyphs
