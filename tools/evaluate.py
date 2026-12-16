"""Evaluate psfix's font naming on a corpus.

    python3 -I tools/evaluate.py [-v] [--shapes] [--no-extended] FILE.ps ...

For each font, psfix guesses as if the file had no DVIPSBitmapFont
comments, and the guess is compared with:

- the comments, where the file has them (ground truth; a different name
  that draws the characters used like the true font counts as
  "equivalent": the output is the same);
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
from psfix import candidates, dvips, match, naming, profile, render, shape  # noqa: E402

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


def looks_same(font, f: dvips.DvipsFile, cand, truth: str, truth_pt: float) -> bool:
    """Whether psfix's choice draws the characters used like the true font
    (mean r under shape.LOOKALIKE): a different name, the same output."""
    found = candidates.find_tfms(truth)
    p = profile.load()
    t = found[0] if found else (p.tfm(truth) if p is not None and truth in p else None)
    if t is None:
        return False
    dpi = f.resolution[0]

    def draw(name, design, mag):
        g = render.render(name, match.pk_resolution(dpi, f.mag, mag), None, design_pt=design)
        return None if g is None else {c: g[c].image if c in g else None for c in font.glyphs}
    a = draw(cand.name, cand.tfm.design_size, cand.mag)
    b = draw(truth, t.design_size, truth_pt / t.design_size)
    if a is None or b is None or any(v is None for v in a.values()):
        return False
    return shape.mean_ratio(a, b) < shape.LOOKALIKE


def installed(name: str) -> bool:
    p = profile.load()
    return bool(candidates.find_tfms(name)) or (p is not None and name in p)


def verdict_of(font, f, hints, cand, m, shapes: bool) -> tuple[str, str, str]:
    """(kind, verdict, detail) for naming ``font`` by ``cand``: kind "truth"
    (the DVIPSBitmapFont comment), "hint" (Andras's option), or ""."""
    if font.comment:
        c = font.comment
        ok = (cand is not None and m.status != "none" and cand.name == c.tfm
              and abs(cand.size_pt / c.size_pt - 1) < 0.01)
        tied = any(s.cand.name == c.tfm and abs(s.cand.size_pt / c.size_pt - 1) < 0.01
                   for s in m.tied())
        same = (not ok and shapes and cand is not None and m.status != "none"
                and looks_same(font, f, cand, c.tfm, c.size_pt))
        # The true font is not installed, and psfix's choice draws the
        # original's shapes well: a stand-in, not an error.
        stand_in = (not ok and not same and installed(c.tfm) is False and m.fit is not None
                    and m.fit <= shape.GOOD_SHAPE and m.status != "none")
        v = ("right" if ok else "equivalent" if same else "stand-in" if stand_in
             else "truth-tied" if tied else "WRONG")
        return "truth", v, "" if ok else f" truth={c.tfm} {c.size_pt:g}pt"
    if font.key in hints:
        name, mag = hints[font.key]
        if name == "keep":
            return "hint", "gain" if m.status == "sure" else "kept", ""
        # pkfix-helper's scale includes the DVI magnification.
        agree = cand is not None and cand.name == name and (
            mag is None or abs(cand.mag * f.mag / 1000 / mag - 1) < 0.01)
        same = False
        if not agree and shapes and cand is not None and m.status != "none" and mag:
            hint_t = candidates.find_tfms(name)
            if hint_t:
                size = hint_t[0].design_size * mag / (f.mag / 1000)
                same = looks_same(font, f, cand, name, size)
        v = "agree" if agree else "equivalent" if same else "DISAGREE"
        return "hint", v, "" if agree else f" hint={name}@{mag if mag else '*'}"
    return "", "", ""


def describe(m: match.Match, b=None) -> str:
    b = b or m.best
    if b is None:
        return "-"
    return f"{b.cand} ({b.dx_exact}/{len(m.font.glyphs)} dx)"


def main(argv: list[str]) -> int:
    verbose = "-v" in argv
    shapes = "--shapes" in argv
    extended = "--no-extended" not in argv
    context = "--no-context" not in argv
    paths = [Path(a) for a in argv if not a.startswith("-")]
    tfms = candidates.tfm_set()
    print(f"{len(tfms)} candidate TFMs", file=sys.stderr)
    main_tot: Counter = Counter()
    drafts_tot: Counter = Counter()
    t0 = time.time()
    for path in paths:
        # Knuth's fascicle drafts are extreme cases (66 fonts, scripts
        # nobody has); they are counted apart (Andras, 9 Dec 2026).
        tot = drafts_tot if path.name.startswith("fasc") else main_tot
        try:
            f = dvips.read(path)
        except dvips.NotDvipsError as e:
            print(f"{path.name}: refused ({e})")
            tot["refused"] += 1
            continue
        hints = read_hints(path) or {}
        dpi = f.resolution[0]
        lines = []
        first = {font.key: naming.guess(font, f, tfms, shapes=shapes, extended=extended)
                 for font in f.fonts}
        final = {}
        for font in f.fonts:
            m = first[font.key]
            if context and m.status != "sure":
                # As naming.name_fonts does: again, with the sizes of the
                # document's sure fonts.
                sure = [o.best.cand for k, o in first.items()
                        if k != font.key and o.status == "sure" and o.best]
                if sure:
                    ctx = candidates.Context(tuple(sorted({c.size_pt for c in sure})),
                                             frozenset(candidates.family_of(c.name) for c in sure))
                    m = naming.guess(font, f, tfms, shapes=shapes, extended=extended, context=ctx)
            final[font.key] = m
        # As naming.name_fonts does: a look-alike whose TFM the document's
        # sure fonts already use.
        alts = dict(zip(final, naming.fewer_fonts(
            [(font, m, m.best.cand.name if m.best else None, m.status == "sure")
             for font, m in zip(f.fonts, final.values())]))) if context else {}
        # As naming.name_fonts does: the default action for weak fonts,
        # and common look-alikes for sure fonts with an unusual name.
        names = [naming.Naming(font, "guess", final[font.key].status,
                               (alts.get(font.key) or final[font.key].best).cand
                               if final[font.key].best else None, final[font.key], "")
                 for font in f.fonts]
        chosen = {n.font.key: n for n in naming.choose(names)}
        for font in f.fonts:
            m = final[font.key]
            b = alts.get(font.key) or m.best
            if b is not m.best:
                tot["renamed to a TFM already used"] += 1
            n = chosen[font.key]
            if m.status == "sure" and b is not None and n.cand != b.cand:
                tot["renamed to a common look-alike"] += 1
            tot["fonts"] += 1
            tot[m.status] += 1
            kind, v, detail = verdict_of(font, f, hints, b.cand if b else None, m, shapes)
            verdict = f"{v}[{m.status}]{detail}" if kind else ""
            if kind:
                tot[f"{kind} {v}[{m.status}]"] += 1
            if m.status == "weak":
                doubt = m.doubt or "unknown"
                action = "replaced" if n.accepted else "kept"
                tot[f"weak {doubt}, {action}"] += 1
                if n.accepted:
                    k2, v2, d2 = verdict_of(font, f, hints, n.cand, m, shapes)
                    if k2:
                        tot[f"weak replaced: {k2} {v2}"] += 1
                    verdict += f" | fix: {n.cand} {v2}{d2}"
                else:
                    verdict += f" | fix: {n.choice}"
                verdict += f" | {doubt}: {m.doubt_reason}"
            if verbose or "WRONG" in verdict or "DISAGREE" in verdict or (
                    m.status != "sure" and "agree" not in verdict and "right" not in verdict
                    and "equivalent" not in verdict):
                lines.append(f"  {font.key:8} n={len(font.glyphs):3} {describe(m, b):36} "
                             f"{m.status:4} {verdict}  {m.reason}")
        print(f"{path.name}: {len(f.fonts)} fonts, {dpi} dpi, mag {f.mag}"
              + (", comments" if f.has_comments else ""))
        print("\n".join(lines)) if lines else None
    print(f"\n{time.time() - t0:.1f}s")
    for k in sorted(main_tot):
        print(f"  {k}: {main_tot[k]}")
    if drafts_tot:
        print("Knuth's drafts (fasc*), apart:")
        for k in sorted(drafts_tot):
            print(f"  {k}: {drafts_tot[k]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
