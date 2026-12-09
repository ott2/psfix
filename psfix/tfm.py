"""Read TeX font metric (TFM) files.

Only what psfix needs: the design size, the checksum, and the width of
each character.  The format is described in Knuth's tftopl.web, part 2.
"""

from __future__ import annotations

import functools
import struct
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


class TFMError(ValueError):
    """The data is not a valid TFM file."""


def _fix_word(raw: int) -> float:
    """A TFM fix_word: a signed 32-bit number with 20 fraction bits."""
    if raw >= 1 << 31:
        raw -= 1 << 32
    return raw / (1 << 20)


@dataclass(frozen=True)
class TFM:
    name: str
    checksum: int
    design_size: float                # in TeX points
    widths: dict[int, float] = field(repr=False)  # code -> width, in design-size units
    heights: dict[int, float] = field(repr=False, default_factory=dict)
    depths: dict[int, float] = field(repr=False, default_factory=dict)
    # From the extended set (psfix.profile), not the default families:
    # less likely a priori.
    extended: bool = field(default=False, compare=False)

    def width_pt(self, code: int, scale: float = 1.0) -> float:
        """Width of a character in TeX points, at `scale` times the design size."""
        return self.widths[code] * self.design_size * scale

    def height_pt(self, code: int, scale: float = 1.0) -> float:
        return self.heights[code] * self.design_size * scale

    def depth_pt(self, code: int, scale: float = 1.0) -> float:
        return self.depths[code] * self.design_size * scale


def parse_tfm(data: bytes, name: str = "") -> TFM:
    if len(data) < 24:
        raise TFMError(f"{name}: too short for a TFM file")
    lf, lh, bc, ec, nw, nh, nd, ni, nl, nk, ne, np_ = struct.unpack(">12H", data[:24])
    if lf * 4 > len(data):
        raise TFMError(f"{name}: file is shorter ({len(data)}) than its length field ({lf * 4})")
    data = data[:lf * 4]    # TeX ignores anything after; some installed TFMs are padded
    if lh < 2 or not (bc <= ec + 1) or ec > 255:
        raise TFMError(f"{name}: bad header")
    if lf != 6 + lh + (ec - bc + 1) + nw + nh + nd + ni + nl + nk + ne + np_:
        raise TFMError(f"{name}: table sizes do not add up")
    words = struct.unpack(f">{lf}I", data)
    header = 6
    checksum = words[header]
    design_size = _fix_word(words[header + 1])
    char_info = header + lh
    width_table = char_info + (ec - bc + 1)
    height_table = width_table + nw
    depth_table = height_table + nh
    widths: dict[int, float] = {}
    heights: dict[int, float] = {}
    depths: dict[int, float] = {}
    for code in range(bc, ec + 1):
        info = words[char_info + code - bc]
        width_index = info >> 24
        height_index = (info >> 20) & 0xF
        depth_index = (info >> 16) & 0xF
        if width_index == 0:
            continue                      # character does not exist
        if width_index >= nw or height_index >= nh or depth_index >= nd:
            raise TFMError(f"{name}: index out of range for code {code}")
        widths[code] = _fix_word(words[width_table + width_index])
        heights[code] = _fix_word(words[height_table + height_index])
        depths[code] = _fix_word(words[depth_table + depth_index])
    return TFM(name=name, checksum=checksum, design_size=design_size,
               widths=widths, heights=heights, depths=depths)


def read_tfm(path: str | Path) -> TFM:
    path = Path(path)
    return parse_tfm(path.read_bytes(), name=path.stem)


@functools.cache
def find_tfm(name: str) -> TFM | None:
    """Look a TFM up with kpsewhich; None if TeX does not have it.

    Never asks kpathsea to generate a missing TFM (no mktextfm).
    """
    try:
        result = subprocess.run(
            ["kpsewhich", "-no-mktex=tfm", f"{name}.tfm"],
            capture_output=True, text=True, check=False,
        )
    except FileNotFoundError:
        return None
    path = result.stdout.strip()
    if result.returncode != 0 or not path:
        return None
    return read_tfm(path)
