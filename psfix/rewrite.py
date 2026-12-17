"""Replace named bitmap fonts in dvips PostScript by Type 1 fonts, and make the PDF.

Each bitmap font that is named and sure (or accepted) becomes a resident
font definition, in dvips's own form for Type 1 fonts:

    /Fa <widths> {} N SIZE /CMR10 rf

``rf`` comes from dvips's ``texps.pro``, read from the TeX installation
and put in the prologue with the Type 1 font programs (TeX Live's own
``.pfb`` files, as pdfTeX's map names them).  The widths are the
original document's escapements, so every character advances exactly as
it did in the bitmap font and the layout cannot drift; dvips would put
the TFM widths there, rounded the same way, so for the right font they
agree.

Whole fonts are embedded: Ghostscript subsets them when it writes the
PDF, which is the output that matters.  The rewritten PostScript is only
an intermediate (``psfix fix --ps``).

Fonts stay bitmaps when they are not named with confidence, have no
Type 1 version, lack a character in it, are scaled by dvips (``dfs``),
or sit in an embedded figure (which has its own TeXDict, without
``rf``).  psfix never runs the document itself: Ghostscript does, with
``-dSAFER``.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import render, type1
from .dvips import BitmapFont, DvipsFile

GS_TIMEOUT = 600   # seconds for one document


class RewriteError(RuntimeError):
    pass


# dvips 5.9x (with bitmap fonts at a FontMatrix of 1/66.67, for PDF) follows
# each bitmap font by a line scaling it back to pixel units:
#     /Fa load 0 Fa currentfont 66.6666666666667 scalefont put
# It must go with the definition, or it scales the Type 1 font too.  The
# lines that save and restore FMat, FBB and IEn around it balance each
# other and are left alone.
_SCALEFONT = re.compile(rb"\s*/(\S+)\s+load\s+0\s+(\S+)\s+currentfont\s+[\d.]+\s+scalefont\s+put")


def _span(data: bytes, font: BitmapFont) -> tuple[int, int]:
    """The bytes to replace: the definition, and the rescaling line after it, if any."""
    a, b = font.span
    m = _SCALEFONT.match(data, b)
    if m and m.group(1).decode("latin-1") == font.id == m.group(2).decode("latin-1"):
        b = m.end()
    return a, b


@dataclass
class Decision:
    """What happens to one bitmap font."""
    font: BitmapFont
    naming: object                 # naming.Naming
    pfb: Path | None = None        # the Type 1 file, if the font is replaced
    fontname: str = ""             # its PostScript name (CMR10)
    kept: str = ""                 # why it stays a bitmap, if it does

    @property
    def replaced(self) -> bool:
        return self.pfb is not None


def widths(font: BitmapFont) -> str:
    """The width list ``rf`` reads: from code 255 down to 0, ``n[`` for a
    run of n unused codes, else the escapement in pixels.  ``rf`` pops
    them for code 0 first, so code 0 is written last."""
    parts: list[str] = []
    skip = 0
    for code in range(255, -1, -1):
        g = font.glyphs.get(code)
        if g is None:
            skip += 1
            continue
        if skip:
            parts.append(f"{skip}[")
            skip = 0
        parts.append(str(int(g.dx)))
    if skip:
        parts.append(f"{skip}[")
    return " ".join(parts)


def definition(font: BitmapFont, size_px: float, fontname: str) -> str:
    """The resident-font definition for ``font``, in lines of at most 72 characters."""
    words = [f"/{font.id}"] + widths(font).split() + ["{}", str(len(font.glyphs)),
                                                      f"{size_px:.4f}", f"/{fontname}", "rf"]
    lines, line = [], ""
    for w in words:
        if line and len(line) + 1 + len(w) > 72:
            lines.append(line)
            line = w
        else:
            line = f"{line} {w}" if line else w
    lines.append(line)
    return "\n".join(lines)


def size_px(naming, dvi: DvipsFile) -> float:
    """The font's size in the document's pixels: points x DVI magnification x dpi."""
    return naming.cand.size_pt * dvi.mag / 1000 * dvi.resolution[0] / 72.27


def decide(dvi: DvipsFile, names: list) -> list[Decision]:
    """For each font (in ``names``, a list of ``naming.Naming``), whether it is replaced, by what."""
    out = []
    for n in names:
        d = Decision(n.font, n)
        font = n.font
        if not n.substitute:
            d.kept = {"keep": "kept as a bitmap by the mapping file",
                      "none": "not named"}.get(n.status, f"{n.status}: {n.reason}")
            if n.status == "weak" and n.choice:
                d.kept = "weak; " + n.choice.removeprefix("kept: ")
        elif font.scope:
            d.kept = "in an embedded figure or section (not handled yet)"
        elif font.scale != 1.0:
            d.kept = "scaled by dvips (dfs; not handled yet)"
        else:
            name = n.cand.name
            pfb = render.find_pfb(name) if name in render.font_map() else None
            if pfb is None:
                d.kept = f"{name} has no Type 1 version in the TeX installation"
            else:
                try:
                    fontname, _, codes = type1.font_info(type1.pfb_to_pfa(pfb.read_bytes()))
                except (OSError, type1.Type1Error) as e:
                    d.kept = f"cannot read {pfb.name}: {e}"
                else:
                    missing = sorted(set(font.glyphs) - set(codes))
                    if missing:
                        d.kept = f"{pfb.name} lacks character(s) {missing}"
                    else:
                        d.pfb, d.fontname = pfb, fontname
        out.append(d)
    return out


@dataclass
class Outcome:
    """What ``fix`` reports about its decisions."""
    replaced: list[Decision]
    variants: list[Decision]       # replaced on a close call between fonts that draw alike
    check: list[Decision]          # replaced on a guess worth a look
    kept: list[Decision]           # left as bitmaps
    unsure: list[Decision]         # kept for doubt (weak or unnamed), and the guesses to check


def outcome(decisions: list[Decision]) -> Outcome:
    replaced = [d for d in decisions if d.replaced]
    kept = [d for d in decisions if not d.replaced]
    guessed = [d for d in replaced if d.naming.status == "weak"]
    variants = [d for d in guessed if d.naming.match and d.naming.match.doubt == "variant"]
    check = [d for d in guessed if d not in variants]
    unsure = [d for d in kept if d.naming.status in ("weak", "none")] + check
    return Outcome(replaced, variants, check, kept, unsure)


def texps() -> bytes:
    """dvips's texps.pro (which defines ``rf``), from the TeX installation."""
    path = render._kpsewhich("texps.pro")
    if path is None:
        raise RewriteError("texps.pro (from dvips) not found with kpsewhich")
    return path.read_bytes()


def rewrite(dvi: DvipsFile, decisions: list[Decision]) -> bytes:
    """The document with the replaced fonts' definitions swapped in."""
    data = dvi.data
    chosen = [d for d in decisions if d.replaced]
    if not chosen:
        return data
    block = []
    if b"%%BeginProcSet: texps.pro" not in data:
        block.append(b"%%BeginProcSet: texps.pro 0 0\n" + texps().rstrip(b"\n")
                     + b"\n%%EndProcSet\n")
    for pfb in dict.fromkeys(d.pfb for d in chosen):
        pfa = type1.pfb_to_pfa(pfb.read_bytes())
        name = next(d.fontname for d in chosen if d.pfb == pfb)
        block.append(f"%%BeginFont: {name}\n".encode() + pfa.rstrip(b"\n")
                     + b"\n%%EndFont\n")
    # Replace the definitions from the end, so that earlier offsets hold.
    for d in sorted(chosen, key=lambda d: d.font.span[0], reverse=True):
        a, b = _span(dvi.data, d.font)
        new = definition(d.font, size_px(d.naming, dvi), d.fontname).encode("ascii")
        data = data[:a] + new + data[b:]
    # The fonts and rf go before the setup line, where the definitions are read.
    start = dvi.setup
    return data[:start] + b"".join(block) + data[start:]


def to_pdf(ps: bytes, out: Path) -> None:
    """Run Ghostscript's pdfwrite on ``ps`` (under -dSAFER) and write ``out``
    atomically: a temporary file beside it, renamed when complete."""
    out = Path(out)
    fd, tmp = tempfile.mkstemp(prefix=".psfix-", suffix=".pdf", dir=out.parent or ".")
    os.close(fd)
    try:
        try:
            r = subprocess.run(
                ["gs", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dQUIET", "-sDEVICE=pdfwrite",
                 f"-sOutputFile={tmp}", "-"],
                input=ps, capture_output=True, timeout=GS_TIMEOUT, check=False)
        except FileNotFoundError:
            raise RewriteError("Ghostscript (gs) not found") from None
        except subprocess.TimeoutExpired:
            raise RewriteError(f"Ghostscript took more than {GS_TIMEOUT} s") from None
        if r.returncode != 0 or os.path.getsize(tmp) == 0:
            msg = (r.stdout + r.stderr).decode("latin-1", "replace").strip().splitlines()
            errors = [x.strip() for x in msg if "Error" in x] or msg[-3:]
            raise RewriteError("Ghostscript failed: " + " / ".join(errors[:3]))
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
