"""Decode dvips glyph bitmaps, and compare glyph shapes.

dvips writes each character's bitmap in one of two forms, chosen by the
prologue:

- ``tex.pro``: plain rows, each padded to a whole byte, most significant
  bit first (the ``imagemask`` layout).
- ``texc.pro``: a byte code that edits a row buffer kept from one row to
  the next.  Each byte ``b`` is an operation ``b // 18`` with an argument
  ``b % 18``; ``cp`` is the byte position in the row:

  ==  ===========================================================
  0   skip arg bytes, copy 1 byte from the data
  1   as 0, then end the row
  2   copy arg+1 bytes from the data
  3   as 2, then end the row
  4   skip arg bytes, shift one byte left (see ``_lsh``)
  5   as 4, then end the row
  6   skip arg bytes, shift one byte right (see ``_rsh``)
  7   as 6, then end the row
  8   skip arg+1 bytes
  9   end the row, and repeat it arg more times
  10  set arg+1 bytes to 255
  11  set arg+1 bytes to 0
  12  skip arg bytes, copy 2 bytes from the data
  13  as 12, then end the row
  14  end the row
  ==  ===========================================================

  Ending a row emits the buffer and moves ``cp`` back to 0.

This module is written from the behaviour of those prologues; it reads
the bytes as data and runs nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

from .dvips import Glyph, ParseError


@dataclass(frozen=True)
class Image:
    """A 1-bit image.  ``rows[y]`` holds row y; bit ``width - 1 - x`` is pixel x."""
    width: int
    height: int
    rows: tuple[int, ...]

    def __post_init__(self):
        if len(self.rows) != self.height:
            raise ValueError("row count does not match height")

    def pixel(self, x: int, y: int) -> bool:
        return bool(self.rows[y] >> (self.width - 1 - x) & 1)

    @property
    def ink(self) -> int:
        """Number of black pixels."""
        return sum(r.bit_count() for r in self.rows)

    def ink_box(self) -> tuple[int, int, int, int] | None:
        """(x0, y0, x1, y1) of the black pixels, exclusive at the far end; None if blank."""
        ys = [y for y, r in enumerate(self.rows) if r]
        if not ys:
            return None
        union = 0
        for r in self.rows:
            union |= r
        x0 = self.width - union.bit_length()
        x1 = self.width - ((union & -union).bit_length() - 1)
        return x0, ys[0], x1, ys[-1] + 1

    def crop(self) -> Image:
        """The image cut down to its ink box (an empty 0 x 0 image if blank)."""
        box = self.ink_box()
        if box is None:
            return Image(0, 0, ())
        x0, y0, x1, y1 = box
        w = x1 - x0
        mask = (1 << w) - 1
        shift = self.width - x1
        return Image(w, y1 - y0, tuple((r >> shift) & mask for r in self.rows[y0:y1]))

    def text(self, on: str = "#", off: str = ".") -> str:
        """The image as lines of text, for tests and debugging."""
        return "\n".join(
            "".join(on if self.pixel(x, y) else off for x in range(self.width))
            for y in range(self.height))

    @classmethod
    def from_text(cls, text: str, on: str = "#") -> Image:
        lines = [ln for ln in text.strip("\n").split("\n")]
        width = max((len(ln) for ln in lines), default=0)
        rows = tuple(sum(1 << (width - 1 - x) for x, c in enumerate(ln) if c == on)
                     for ln in lines)
        return cls(width, len(lines), rows)


def _rows_to_image(width: int, rows: list[bytes]) -> Image:
    nbytes = (width + 7) // 8
    pad = nbytes * 8 - width
    return Image(width, len(rows), tuple(int.from_bytes(r, "big") >> pad for r in rows))


def decode_plain(width: int, height: int, data: bytes) -> Image:
    """Rows padded to whole bytes, most significant bit first (tex.pro)."""
    nbytes = (width + 7) // 8
    if len(data) < nbytes * height:
        raise ParseError(f"bitmap has {len(data)} bytes, needs {nbytes * height}")
    return _rows_to_image(width, [data[y * nbytes:(y + 1) * nbytes] for y in range(height)])


def _lsh(b: int) -> int:
    if b == 0:
        return 1
    if b == 255:
        return 254
    return (b + b) & 255 | (b & 1)


def _rsh(b: int) -> int:
    if b == 0:
        return 128
    if b == 255:
        return 127
    return b // 2 | (b & 128)


def decode_compressed(width: int, height: int, data: bytes) -> Image:
    """The texc.pro byte code (see the module docstring)."""
    nbytes = (width + 7) // 8
    row = bytearray(nbytes)
    rows: list[bytes] = []
    gp = 0          # position in data
    repeat = 0

    def need(n: int) -> None:
        if gp + n > len(data):
            raise ParseError("compressed bitmap ends early")

    def put(cp: int, chunk: bytes | bytearray) -> None:
        if cp + len(chunk) > nbytes:
            raise ParseError("compressed bitmap writes past the end of a row")
        row[cp:cp + len(chunk)] = chunk

    while len(rows) < height:
        if repeat:
            repeat -= 1
            rows.append(bytes(row))
            continue
        cp = 0
        while True:
            need(1)
            op, arg = divmod(data[gp], 18)
            gp += 1
            end = False
            if op in (0, 1, 12, 13):
                n = 2 if op >= 12 else 1
                cp += arg
                need(n)
                put(cp, data[gp:gp + n])
                gp += n
                cp += n
                end = op in (1, 13)
            elif op in (2, 3):
                n = arg + 1
                need(n)
                put(cp, data[gp:gp + n])
                gp += n
                cp += n
                end = op == 3
            elif op in (4, 5, 6, 7):
                cp += arg
                if cp >= nbytes:
                    raise ParseError("compressed bitmap shifts past the end of a row")
                row[cp] = _lsh(row[cp]) if op < 6 else _rsh(row[cp])
                cp += 1
                end = op in (5, 7)
            elif op == 8:
                cp += arg + 1
            elif op == 9:
                repeat = arg
                end = True
            elif op in (10, 11):
                put(cp, bytes([255 if op == 10 else 0]) * (arg + 1))
                cp += arg + 1
            else:                   # 14 (bytes 252-255)
                end = True
            if end:
                rows.append(bytes(row))
                break
    return _rows_to_image(width, rows)


def decode(glyph: Glyph, compressed: bool) -> Image:
    """The glyph's bitmap, as an image of glyph.width by glyph.height."""
    if glyph.width == 0 or glyph.height == 0:
        return Image(glyph.width, 0, ()) if glyph.height == 0 else Image(0, glyph.height, (0,) * glyph.height)
    if compressed:
        return decode_compressed(glyph.width, glyph.height, glyph.bitmap)
    return decode_plain(glyph.width, glyph.height, glyph.bitmap)


def _shifted_xor(a: Image, b: Image, dx: int, dy: int) -> int:
    """Pixels that differ when b's top left is placed at (dx, dy) in a's frame."""
    # Right-align both rows on the frame's right edge; ints need no left edge.
    right = max(a.width, dx + b.width)
    total = 0
    for y in range(min(0, dy), max(a.height, dy + b.height)):
        ra = a.rows[y] << (right - a.width) if 0 <= y < a.height else 0
        yb = y - dy
        rb = b.rows[yb] << (right - dx - b.width) if 0 <= yb < b.height else 0
        total += (ra ^ rb).bit_count()
    return total


def difference(a: Image, b: Image, slack: int = 2) -> int:
    """Differing pixels between two glyph shapes.

    Both are cut to their ink boxes and laid top-left to top-left, then
    moved against each other by up to ``slack`` pixels each way; the
    smallest count is returned.  Shifting matters because a renderer
    can place a glyph a pixel differently and still draw the same shape.
    """
    a, b = a.crop(), b.crop()
    return min(_shifted_xor(a, b, dx, dy)
               for dx in range(-slack, slack + 1) for dy in range(-slack, slack + 1))
