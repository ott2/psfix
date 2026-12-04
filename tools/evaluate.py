"""Evaluate psfix's font naming on a corpus.

    python3 -I tools/evaluate.py [-v] [--shapes] FILE.ps ...

For each font, psfix guesses as if the file had no DVIPSBitmapFont
comments, and the guess is compared with:

- the comments, where the file has them (ground truth);
- Andras's pkfix-helper options, from NAME.pkfixh or NAME.pdf.pkfixh
  beside the file (hints, not truth: see CLAUDE.md).  Fonts without an
  option are compared with nothing.  pkfix-helper's scales include the
  DVI magnification; psfix's don't.

Output: one line per font that is wrong, disagrees, or is unsure (all
fonts with -v), then totals.
"""

from __future__ import annotations

import re
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from psfix import candidates, dvips, match, shape  # noqa: E402

_OPT_F = re.compile(r"-f\s*([A-Za-z_0-9]+)=([A-Za-z0-9_-]+)(?:@\\?([*\d.]+)X?)?")
_OPT_K = re.compile(r"-k\s*([A-Za-z_0-9]+)")
_FIGURE_ID = re.compile(r"^(F[A-Za-z]+)_(S?)0*(\d+)$")


def font_key(pkfixh_id: str) -> str:
    """pkfix-helper's id for a figure or section font (Fa_1, Fa_S02) as a psfix key."""
    m = _FIGURE_ID.match(pkfixh_id)
    if not m:
        return pkfixh_id
    return f"{'sec' if m.group(2) else 'doc'}{m.group(3)}/{m.group(1)}"


def read_hints(ps: Path) -> dict[str, tuple[str, float | None]] | None:
    """font key -> (tfm, mag or None), with tfm "keep" for -k."""
    for opt in (ps.with_suffix(".pkfixh"), ps.with_suffix(".pdf.pkfixh")):
        if opt.exists():
            text = opt.read_text(errors="replace")
            hints: dict[str, tuple[str, float | None]] = {}
            for m in _OPT_F.finditer(text):
                mag = None if m.group(3) in (None, "*") else float(m.group(3))
                hints[font_key(m.group(1))] = (m.group(2), mag)
            for m in _OPT_K.finditer(text):
                hints[font_key(m.group(1))] = ("keep", None)
            return hints
    return None


def describe(m: match.Match) -> str:
    b = m.best
    if b is None:
        return "-"
    return f"{b.cand} ({b.dx_exact}/{len(m.font.glyphs)} dx)"


def main(argv: list[str]) -> int:
    verbose = "-v" in argv
    shapes = "--shapes" in argv
    paths = [Path(a) for a in argv if not a.startswith("-")]
    tfms = candidates.tfm_set()
    print(f"{len(tfms)} candidate TFMs", file=sys.stderr)
    tot: Counter = Counter()
    t0 = time.time()
    for path in paths:
        try:
            f = dvips.read(path)
        except dvips.NotDvipsError as e:
            print(f"{path.name}: refused ({e})")
            tot["refused"] += 1
            continue
        hints = read_hints(path) or {}
        dpi = f.resolution[0]
        lines = []
        for font in f.fonts:
            m = match.match_font(font, tfms, dpi, f.mag)
            if shapes:
                m = shape.refine(m, f.compressed, dpi, f.mag)
            tot["fonts"] += 1
            tot[m.status] += 1
            b = m.best
            verdict = ""
            if font.comment:
                c = font.comment
                ok = (b is not None and m.status != "none" and b.cand.name == c.tfm
                      and abs(b.cand.size_pt / c.size_pt - 1) < 0.01)
                tied = any(s.cand.name == c.tfm and abs(s.cand.size_pt / c.size_pt - 1) < 0.01
                           for s in m.tied())
                verdict = ("right" if ok else "truth-tied" if tied else "WRONG") + f"[{m.status}]"
                tot[f"truth {verdict}"] += 1
                if not ok:
                    verdict += f" truth={c.tfm} {c.size_pt:g}pt"
            elif font.key in hints:
                name, mag = hints[font.key]
                if name == "keep":
                    verdict = "gain" if m.status == "sure" else "kept"
                else:
                    # pkfix-helper's scale includes the DVI magnification.
                    agree = b is not None and b.cand.name == name and (
                        mag is None or abs(b.cand.mag * f.mag / 1000 / mag - 1) < 0.01)
                    verdict = ("agree" if agree else "DISAGREE") + f"[{m.status}]"
                    if not agree:
                        verdict += f" hint={name}@{mag if mag else '*'}"
                tot[f"hint {verdict.split(' ')[0]}"] += 1
            if verbose or "WRONG" in verdict or "DISAGREE" in verdict or (
                    m.status != "sure" and "agree" not in verdict and "right" not in verdict):
                lines.append(f"  {font.key:8} n={len(font.glyphs):3} {describe(m):36} "
                             f"{m.status:4} {verdict}  {m.reason}")
        print(f"{path.name}: {len(f.fonts)} fonts, {dpi} dpi, mag {f.mag}"
              + (", comments" if f.has_comments else ""))
        print("\n".join(lines)) if lines else None
    print(f"\n{time.time() - t0:.1f}s")
    for k in sorted(tot):
        print(f"  {k}: {tot[k]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
