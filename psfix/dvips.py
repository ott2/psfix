"""Read the bitmap fonts in a PostScript file made by dvips.

The file is read as data and never executed.  What is read:

- the resolution, from the `TeXDict begin W H MAG XRES YRES` line;
- each Type 3 bitmap font, `/Fa NCHARS MAXCODE+1 df ... E`, with each
  character's metrics and bitmap;
- the `%DVIPSBitmapFont: Fa cmr10 10 42` comments, where newer dvips
  wrote them.

Character definitions, as dvips's tex.pro and texc.pro read them:

    <HEX>CODE D        character CODE
    <HEX>I             the character after the previous one
    [<HEX>... W H X Y DX CODE D   (or I)   the long form, for large values

In the short form the last five bytes of HEX are W H X Y DX.  In both forms
the bitmap is W by H pixels, its reference point is at (128 - X, Y - 127)
from the top left, and DX is the escapement in whole pixels.
"""

from __future__ import annotations

import gzip
import re
from dataclasses import dataclass, field
from pathlib import Path


class NotDvipsError(ValueError):
    """The file is not PostScript from dvips, or has no bitmap fonts to fix.
    ``kind`` says which (for a census); ``creator`` is the %%Creator, if read."""
    kind = "not dvips"

    def __init__(self, message: str, creator: str = ""):
        super().__init__(message)
        self.creator = creator


class NotPostScriptError(NotDvipsError):
    kind = "not PostScript"


class NoBitmapFontsError(NotDvipsError):
    kind = "no bitmap fonts"


class ParseError(ValueError):
    """A bitmap font definition could not be read."""


@dataclass(frozen=True)
class Glyph:
    code: int
    width: int        # bitmap width, pixels
    height: int       # bitmap height, pixels
    hoff: int         # x of the bitmap's left edge, from the reference point (tex.pro's Cx;
                      # the negative of GF's hoff)
    voff: int         # pixels from the top edge of the bitmap to the baseline
    dx: int           # escapement, whole pixels
    bitmap: bytes = field(repr=False)  # raw bitmap bytes, without the trailer


@dataclass(frozen=True)
class FontComment:
    """A %DVIPSBitmapFont comment: what dvips itself said the font is."""
    tfm: str
    size_pt: float
    nchars: int


@dataclass
class BitmapFont:
    id: str                       # dvips's name for it: Fa, Fb, ...
    nchars: int
    maxcode: int
    glyphs: dict[int, Glyph]
    span: tuple[int, int]         # byte offsets of "/Fa" ... after "E"
    scope: str = ""               # "" for the main document; else the figure or section
    comment: FontComment | None = None
    scale: float = 1.0            # dvips "dfs" scaling, 1 for plain "df"

    @property
    def codes(self) -> list[int]:
        return sorted(self.glyphs)

    @property
    def key(self) -> str:
        """Unique name in the file: the id, qualified by the scope if any."""
        return f"{self.scope}/{self.id}" if self.scope else self.id


@dataclass
class DvipsFile:
    path: Path | None
    data: bytes = field(repr=False)
    creator: str
    resolution: tuple[int, int]   # (x, y) dots per inch
    compressed: bool              # texc.pro (run-length-encoded bitmaps)
    fonts: list[BitmapFont]
    mag: int = 1000               # DVI magnification, in thousandths
    setup: int = 0                # byte offset of the TeXDict ... @start line

    @property
    def has_comments(self) -> bool:
        return bool(self.fonts) and all(f.comment for f in self.fonts)


_CREATOR = re.compile(rb"^%%Creator:[ \t]*(.*?)[ \t]*\r?$", re.M)
# "TeXDict begin [W H] MAG XRES YRES [(file.dvi)] @start": five numbers from
# dvips 5.49 or so, three in older versions (5.4x).
_TEXDICT = re.compile(rb"TeXDict\s+begin\s+((?:\d+\s+){2,4}\d+)\s*(?:\([^)\r\n]*\)\s*)?@start")
_DPI = re.compile(rb"^%DVIPSParameters:.*?dpi=(\d+)(?:x(\d+))?", re.M)
_DF = re.compile(rb"/([^\s/(){}<>\[\]%]+)\s+(\d+)\s+(\d+)\s+(?:(\d+)\s+(\d+)\s+(dfs)|(df))(?![^\s/(){}<>\[\]%])")
_COMMENT = re.compile(rb"^%DVIPSBitmapFont:[ \t]+(\S+)[ \t]+(\S+)[ \t]+([\d.]+)[ \t]+(\d+)", re.M)
_TOKEN = re.compile(rb"\s*(?:(%[^\r\n]*)|<([0-9A-Fa-f\s]*)>|(\[)|(-?\d+)|([DIE])(?![^\s/(){}<>\[\]%])|(\S+))")
_BEGIN_DOC = re.compile(rb"^%%BeginDocument:[^\r\n]*", re.M)
_END_DOC = re.compile(rb"^%%EndDocument", re.M)
_BEGIN_SECTION = re.compile(rb"^%DVIPSBeginSection", re.M)


def _scopes(data: bytes) -> list[tuple[int, int, str]]:
    """Byte ranges of included documents and dvips sections, innermost last."""
    scopes = []
    depth_starts: list[int] = []
    events = sorted(
        [(m.start(), 1) for m in _BEGIN_DOC.finditer(data)]
        + [(m.start(), -1) for m in _END_DOC.finditer(data)]
    )
    n = 0
    for pos, kind in events:
        if kind == 1:
            depth_starts.append(pos)
        elif depth_starts:
            start = depth_starts.pop()
            if not depth_starts:
                n += 1
                scopes.append((start, pos, f"doc{n}"))
    sections = [m.start() for m in _BEGIN_SECTION.finditer(data)]
    if len(sections) > 1:
        bounds = sections + [len(data)]
        for i in range(len(sections)):
            scopes.append((bounds[i], bounds[i + 1], f"sec{i + 1}"))
    return scopes


def _scope_at(scopes: list[tuple[int, int, str]], pos: int) -> str:
    for start, end, name in scopes:          # documents first, so they win
        if start <= pos < end:
            return name
    return ""


def _glyph(code: int, strings: list[bytes], numbers: list[int] | None) -> Glyph:
    if numbers is None:                      # short form: trailer in the string
        if len(strings) != 1 or len(strings[0]) < 5:
            raise ParseError(f"character {code}: bitmap string too short")
        raw = strings[0]
        w, h, x, y, dx = raw[-5:]
        bitmap = raw[:-5]
    else:
        if len(numbers) != 5:
            raise ParseError(f"character {code}: expected 5 numbers, got {len(numbers)}")
        w, h, x, y, dx = numbers
        bitmap = b"".join(strings)
    return Glyph(code=code, width=w, height=h, hoff=128 - x, voff=y - 127, dx=dx, bitmap=bitmap)


def _read_font(data: bytes, m: re.Match) -> BitmapFont:
    font_id = m.group(1).decode("latin-1")
    nchars, maxcode1 = int(m.group(2)), int(m.group(3))
    scale = 1.0
    if m.group(6):
        num, den = int(m.group(4)), int(m.group(5))
        scale = num / den if den else 1.0
    glyphs: dict[int, Glyph] = {}
    pos = m.end()
    last_code = -1
    strings: list[bytes] = []
    numbers: list[int] = []
    in_array = False
    while True:
        t = _TOKEN.match(data, pos)
        if t is None:
            raise ParseError(f"{font_id}: file ends inside the font definition")
        pos = t.end()
        comment, hexstr, bracket, number, op, other = t.groups()
        if comment is not None:
            continue
        if hexstr is not None:
            strings.append(bytes.fromhex(hexstr.decode("ascii")))
        elif bracket is not None:
            in_array, strings, numbers = True, [], []
        elif number is not None:
            numbers.append(int(number))
        elif op in (b"D", b"I"):
            if op == b"D":
                if not numbers:
                    raise ParseError(f"{font_id}: D without a character code")
                code = numbers.pop()
            else:
                code = last_code + 1
            glyphs[code] = _glyph(code, strings, numbers if in_array else None)
            if not in_array and numbers:
                raise ParseError(f"{font_id}: unexpected numbers before character {code}")
            last_code = code
            strings, numbers, in_array = [], [], False
        elif op == b"E":
            break
        else:
            word = (other or b"").decode("latin-1")
            raise ParseError(f"{font_id}: unexpected {word!r} in the font definition")
    if len(glyphs) != nchars:
        raise ParseError(f"{font_id}: {len(glyphs)} characters found, {nchars} declared")
    return BitmapFont(id=font_id, nchars=nchars, maxcode=maxcode1 - 1, glyphs=glyphs,
                      span=(m.start(), pos), scale=scale)


def parse(data: bytes, path: Path | None = None) -> DvipsFile:
    """Read dvips output (gzipped or not) from bytes."""
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    if not data.startswith(b"%!"):
        raise NotPostScriptError("not a PostScript file (no %! at the start)")
    cm = _CREATOR.search(data, 0, 4096)
    creator = cm.group(1).decode("latin-1") if cm else ""
    td = _TEXDICT.search(data)
    if td is None:
        raise NotDvipsError(f"not dvips output (no TeXDict setup line; creator {creator!r})", creator)
    numbers = td.group(1).split()
    resolution = (int(numbers[-2]), int(numbers[-1]))
    mag = int(numbers[-3]) or 1000
    compressed = b"%%BeginProcSet: texc.pro" in data

    comments = {}
    for c in _COMMENT.finditer(data):
        comments[c.end()] = FontComment(c.group(2).decode("latin-1"), float(c.group(3)), int(c.group(4)))
    comment_ends = sorted(comments)

    scopes = _scopes(data)
    fonts = []
    for m in _DF.finditer(data):
        font = _read_font(data, m)
        font.scope = _scope_at(scopes, m.start())
        # A comment belongs to the font if only whitespace lies between them.
        for end in comment_ends:
            if end <= m.start() and not data[end:m.start()].strip():
                font.comment = comments[end]
                break
        fonts.append(font)
    if not fonts:
        raise NoBitmapFontsError("no bitmap (Type 3) fonts from dvips in the file", creator)
    return DvipsFile(path=path, data=data, creator=creator, resolution=resolution,
                     compressed=compressed, fonts=fonts, mag=mag, setup=td.start())


_VERSION = re.compile(r"\bdvips\S*\s+(\d+\.\d+\w*)", re.I)


def dvips_version(creator: str) -> str:
    """The dvips version in a %%Creator line ("5.58f"), or ""."""
    m = _VERSION.search(creator)
    return m.group(1) if m else ""


def read(path: str | Path) -> DvipsFile:
    """Read a dvips file, gzipped or not."""
    path = Path(path)
    return parse(path.read_bytes(), path)
