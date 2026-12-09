"""Small synthetic dvips-style files for tests.

These imitate the structure of dvips output; they are written by hand
for psfix and contain no material from real documents.
"""


def short_char(code: int | None, bitmap: bytes, w: int, h: int, hoff: int, voff: int, dx: int) -> str:
    """A character in the short form: <bitmap + trailer>CODE D, or ...I if code is None."""
    trailer = bytes([w, h, 128 - hoff, voff + 127, dx])
    hexstr = (bitmap + trailer).hex().upper()
    return f"<{hexstr}>" + ("I" if code is None else f"{code} D")


def long_char(code: int | None, bitmap: bytes, w: int, h: int, hoff: int, voff: int, dx: int) -> str:
    """A character in the long form: [<bitmap>W H X Y DX CODE D."""
    tail = f"{w} {h} {128 - hoff} {voff + 127} {dx}"
    return f"[<{bitmap.hex().upper()}>{tail} " + ("I" if code is None else f"{code} D")


def dvips_file(fonts: str, *, creator: str = "dvips 5.58 Copyright 1986, 1994 Radical Eye Software",
               resolution: int = 600, procset: str = "tex.pro", pages: str = "") -> bytes:
    text = f"""%!PS-Adobe-2.0
%%Creator: {creator}
%%Title: test.dvi
%%Pages: 1
%%EndComments
%DVIPSParameters: dpi={resolution}
%%BeginProcSet: {procset}
/TeXDict 250 dict def TeXDict begin end
%%EndProcSet
TeXDict begin 39158280 55380996 1000 {resolution} {resolution} (test.dvi)
@start
{fonts}
end
%%EndProlog
%%BeginSetup
TeXDict begin
%%EndSetup
%%Page: 1 1
TeXDict begin 1 0 bop {pages} eop end
%%Trailer
end
%%EOF
"""
    return text.encode("latin-1")


# Two fonts: Fa with a short-form A, an I-coded B and a long-form C;
# Fb with a single character.
TWO_FONTS = "\n".join([
    "/Fa 3 68 df" + short_char(65, b"\xff\x81\xff", 8, 3, 0, 3, 40)
    + short_char(None, b"\xf0\xf0", 4, 2, -1, 2, 20),
    long_char(67, b"\xaa" * 4, 300, 2, 5, 1, 260) + " E",
    "/Fb 1 43 df" + short_char(42, b"\x18", 8, 1, 2, 4, 25) + " E",
])

COMMENTED = "\n".join([
    "%DVIPSBitmapFont: Fa cmr10 10 1",
    "/Fa 1 66 df" + short_char(65, b"\xff", 8, 1, 0, 1, 62) + " E",
    "%EndDVIPSBitmapFont",
    "%DVIPSBitmapFont: Fb cmsy10 10.95 1",
    "/Fb 1 3 df" + short_char(2, b"\x18", 8, 1, 0, 1, 60) + " E",
    "%EndDVIPSBitmapFont",
])


def font_def(font, comment: str | None = None) -> str:
    """dvips text defining a BitmapFont (short-form characters, tex.pro)."""
    parts = [f"%DVIPSBitmapFont: {font.id} {comment}"] if comment else []
    body = "".join(short_char(g.code, g.bitmap or bytes(((g.width + 7) // 8) * g.height),
                              g.width, g.height, g.hoff, g.voff, g.dx)
                   for g in sorted(font.glyphs.values(), key=lambda g: g.code))
    parts.append(f"/{font.id} {len(font.glyphs)} {font.maxcode + 1} df{body} E")
    if comment:
        parts.append("%EndDVIPSBitmapFont")
    return "\n".join(parts)
