"""psfix command line.

    psfix fonts FILE.ps [--map M.toml ...] [--write-map OUT.toml]
    psfix fix   FILE.ps [-o OUT.pdf] [--ps OUT.ps] [--map M.toml ...] [--accept-weak]
    psfix census DIR_OR_FILE ... [-o FILES.tsv] [--fonts FONTS.tsv] [--quick] [--resume]

Exit status: 0 done; 1 done, but some fonts are unsure or unnamed;
2 refused (not dvips output, no bitmap fonts) or error.
"""

from __future__ import annotations

import argparse
import textwrap
import sys
from pathlib import Path

from . import __version__, dvips, mapping, naming, pages, rewrite
from .naming import Naming

EXIT_OK, EXIT_UNSURE, EXIT_ERROR = 0, 1, 2


def chars(font) -> str:
    """The characters a font uses, as ASCII where printable."""
    s = "".join(chr(c) if 33 <= c < 127 else "·" for c in font.codes)
    return s if len(s) <= 24 else s[:23] + "…"


def describe(n: Naming) -> str:
    if n.cand is None:
        return "-"
    return f"{n.cand} ({n.cand.size_pt:.4g}pt)"


def evidence(n: Naming) -> str:
    """The reason, with the kind of doubt and fix's choice for a weak font."""
    text = n.reason
    if n.match is not None and n.match.doubt and n.status != "sure":
        text += f"; {n.match.doubt}: {n.match.doubt_reason}"
    if n.choice:
        text += f"; fix: {n.choice}"
    return text


def report(dvi: dvips.DvipsFile, names: list[Naming], out=None) -> None:
    out = out or sys.stdout
    counts = {k: sum(n.status == k for n in names) for k in ("sure", "weak", "none", "keep")}
    what = ", ".join(f"{v} {k}" for k, v in counts.items() if v)
    print(f"{dvi.path.name if dvi.path else 'input'}: {dvi.creator or 'unknown creator'}, "
          f"{dvi.resolution[0]} dpi, {len(names)} bitmap fonts: {what}", file=out)
    rows = [(n.font.key, n.status + ("*" if n.accepted else ""), describe(n), n.source,
             str(len(n.font.glyphs)), chars(n.font), evidence(n))
            for n in naming.least_certain_first(names)]
    head = ("font", "status", "name", "from", "n", "characters", "evidence")
    widths = [max(len(r[i]) for r in rows + [head]) for i in range(6)]
    for r in [head] + rows:
        print("  " + "  ".join(c.ljust(w) for c, w in zip(r, widths)) + "  " + r[6], file=out)
    if any(n.accepted for n in names):
        print("  (weak*: psfix fix replaces it, as shown after \"fix:\")", file=out)
    by_note: dict[str, list[str]] = {}
    for n in naming.least_certain_first(names):
        for note in n.notes:
            by_note.setdefault(note, []).append(n.font.key)
    if by_note:
        print("notes:", file=out)
        for note, keys in by_note.items():
            text = textwrap.fill(note, width=76, initial_indent="    ", subsequent_indent="    ")
            print(f"  {', '.join(keys)}:\n{text}", file=out)


def starter_map(dvi: dvips.DvipsFile, names: list[Naming]) -> str:
    """A mapping file with every font: sure ones set, weak ones commented out."""
    lines = [
        f"# psfix {__version__}: fonts of {dvi.path.name if dvi.path else 'input'}",
        "# Lines that are set are used as they stand.  Weak guesses are commented",
        "# out: check them on the contact sheet, then uncomment, correct, or set",
        '# to "keep" (leave as a bitmap).',
        "",
        "[fonts]",
    ]
    for n in naming.least_certain_first(names):
        key = mapping.toml_key(n.font.key)
        for text in n.notes:
            lines += textwrap.wrap(text, width=74, initial_indent="# ", subsequent_indent="#   ")
        note = f"{n.status}, {n.source}: {n.reason}; chars {chars(n.font)}"
        if n.cand is None or n.status == "keep":
            lines.append(f'{key} = "keep"  # {note}')
        else:
            value = f'{key} = "{n.cand.name} @ {_mag(n.cand.mag)}"'
            lines.append(f"{'' if n.status == 'sure' else '# '}{value}  # {note}")
    return "\n".join(lines) + "\n"


def _mag(mag: float) -> str:
    return f"{mag:.4f}".rstrip("0").rstrip(".") + "X"


def cmd_fonts(args) -> int:
    path = Path(args.file)
    dvi = dvips.read(path)
    m = mapping.load(path, [Path(p) for p in args.map])
    names = naming.name_fonts(dvi, m, shapes=not args.no_shapes, accept_weak=False,
                              use_comments=not args.ignore_comments)
    report(dvi, names)
    if args.write_map:
        out = Path(args.write_map)
        if out.exists() and not args.force:
            print(f"psfix: {out} exists; use --force to overwrite", file=sys.stderr)
            return EXIT_ERROR
        out.write_text(starter_map(dvi, names), encoding="utf-8")
        print(f"wrote {out}")
    return EXIT_OK if all(n.status in ("sure", "keep") for n in names) else EXIT_UNSURE


def default_pdf(path: Path) -> Path:
    """FILE.pdf in the current directory, for FILE.ps or FILE.ps.gz (as ps2pdf does)."""
    name = path.name
    for suffix in (".gz", ".ps", ".eps"):
        if name.lower().endswith(suffix):
            name = name[: -len(suffix)]
    return Path(name + ".pdf")


def cmd_fix(args) -> int:
    path = Path(args.file)
    out = Path(args.output) if args.output else default_pdf(path)
    targets = [out] + ([Path(args.ps)] if args.ps else [])
    for target in targets:
        if target.exists() and not args.force:
            print(f"psfix: {target} exists; use --force to overwrite", file=sys.stderr)
            return EXIT_ERROR
        if target.resolve() == path.resolve():
            print(f"psfix: {target} is the input", file=sys.stderr)
            return EXIT_ERROR
    dvi = dvips.read(path)
    m = mapping.load(path, [Path(p) for p in args.map])
    names = naming.name_fonts(dvi, m, shapes=not args.no_shapes, accept_weak=args.accept_weak,
                              use_comments=not args.ignore_comments, sure_only=args.sure_only)
    decisions = rewrite.decide(dvi, names)
    ps = rewrite.rewrite(dvi, decisions)
    order = ""
    if not args.keep_order and pages.reversed_order(ps):
        try:
            ps = pages.ascending(ps)
            order = "; pages put in reading order (dvips wrote them last first)"
        except pages.OrderError as e:
            order = f"; pages left last first ({e})"
    if args.ps:
        Path(args.ps).write_bytes(ps)
    rewrite.to_pdf(ps, out)
    o = rewrite.outcome(decisions)
    kept, variants, check = o.kept, o.variants, o.check
    print(f"wrote {out}: {len(decisions) - len(kept)} of {len(decisions)} bitmap fonts "
          f"replaced by Type 1 fonts" + order)
    if variants:
        print(f"  {len(variants)} of them on a close call between fonts that draw the characters alike")
    if check:
        print(f"  {len(check)} of them on a guess worth a look:")
        for d in sorted(check, key=lambda d: d.font.key):
            doubt = d.naming.match.doubt_reason if d.naming.match and d.naming.match.doubt_reason \
                else d.naming.reason
            print(f"  {d.font.key:8} {describe(d.naming):28} {chars(d.font):24}  {doubt}")
    if kept:
        print(f"  {len(kept)} kept as bitmaps:")
    for d in sorted(kept, key=lambda d: (naming.ORDER.get(d.naming.status, 9), d.font.key)):
        print(f"  {d.font.key:8} {describe(d.naming):28} {chars(d.font):24}  {d.kept}")
    unsure = o.unsure
    if unsure:
        print(f"  details: psfix fonts {args.file}; to settle a font, set it in"
              f" {mapping.document_map_path(path).name}")
    return EXIT_UNSURE if unsure else EXIT_OK


def cmd_census(args) -> int:
    from . import census
    out = Path(args.output) if args.output else None
    fonts_out = Path(args.fonts) if args.fonts else None
    if args.resume and out is None:
        print("psfix: --resume needs -o", file=sys.stderr)
        return EXIT_ERROR
    for target in (out, fonts_out):
        if target is not None and target.exists() and not (args.force or args.resume):
            print(f"psfix: {target} exists; use --resume to continue it or --force to overwrite",
                  file=sys.stderr)
            return EXIT_ERROR
    paths = [Path(p) for p in args.paths]
    missing = [p for p in paths if not p.exists()]
    if missing:
        print(f"psfix: no such file or directory: {missing[0]}", file=sys.stderr)
        return EXIT_ERROR
    rows = census.run(paths, out=out, fonts_out=fonts_out, quick=args.quick,
                      maps=[Path(p) for p in args.map], resume=args.resume,
                      any_name=args.any_name, progress=None if args.no_progress else sys.stderr)
    print(census.summary(rows), file=sys.stdout if out else sys.stderr)
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="psfix", description="Readable PDFs from old dvips PostScript.")
    p.add_argument("--version", action="version", version=f"psfix {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fonts", help="name the bitmap fonts and report how sure psfix is")
    f.add_argument("file", help="PostScript from dvips (.ps or .ps.gz)")
    f.add_argument("--map", action="append", default=[], metavar="M.toml",
                   help="mapping file (repeatable; FILE.psfix.toml beside the input is read last)")
    f.add_argument("--write-map", metavar="OUT.toml", help="write a starter mapping file")
    f.add_argument("--force", action="store_true", help="overwrite --write-map's file")
    f.add_argument("--no-shapes", action="store_true",
                   help="metrics only: don't render candidates with Metafont")
    f.add_argument("--ignore-comments", action="store_true",
                   help="guess every font, even where dvips named it (for testing)")
    f.set_defaults(func=cmd_fonts)

    x = sub.add_parser("fix", help="replace the bitmap fonts by Type 1 fonts and write a PDF")
    x.add_argument("file", help="PostScript from dvips (.ps or .ps.gz)")
    x.add_argument("-o", "--output", metavar="OUT.pdf", help="the PDF (default: FILE.pdf here)")
    x.add_argument("--ps", metavar="OUT.ps", help="also keep the rewritten PostScript")
    x.add_argument("--map", action="append", default=[], metavar="M.toml",
                   help="mapping file (repeatable; FILE.psfix.toml beside the input is read last)")
    w = x.add_mutually_exclusive_group()
    w.add_argument("--accept-weak", action="store_true",
                   help="replace every weakly matched font by its best guess (by default only "
                        "where a common font draws its characters)")
    w.add_argument("--sure-only", action="store_true",
                   help="keep every weakly matched font as a bitmap")
    x.add_argument("--force", action="store_true", help="overwrite the output files")
    x.add_argument("--keep-order", action="store_true",
                   help="leave pages that dvips wrote last first (dvips -r) in that order")
    x.add_argument("--no-shapes", action="store_true",
                   help="metrics only: don't render candidates with Metafont")
    x.add_argument("--ignore-comments", action="store_true",
                   help="guess every font, even where dvips named it (for testing)")
    x.set_defaults(func=cmd_fix)

    c = sub.add_parser("census", help="survey a collection of PostScript files: which need a look")
    c.add_argument("paths", nargs="+", metavar="DIR_OR_FILE",
                   help="files, or directories searched for *.ps, *.eps (gzipped or not)")
    c.add_argument("-o", "--output", metavar="FILES.tsv",
                   help="one row per file (default: standard output, summary on standard error)")
    c.add_argument("--fonts", metavar="FONTS.tsv", help="also one row per bitmap font")
    c.add_argument("--quick", action="store_true",
                   help="only read the files: don't name the fonts (much faster)")
    c.add_argument("--map", action="append", default=[], metavar="M.toml",
                   help="mapping file for every document (FILE.psfix.toml beside each is read too)")
    c.add_argument("--resume", action="store_true",
                   help="continue the census in -o (and --fonts): skip the files it lists")
    c.add_argument("--force", action="store_true", help="overwrite the output files")
    c.add_argument("--any-name", action="store_true",
                   help="in directories, read every file that starts as PostScript, whatever its name")
    c.add_argument("--no-progress", action="store_true", help="no line per file on standard error")
    c.set_defaults(func=cmd_census, file="")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except dvips.NotDvipsError as e:
        print(f"psfix: {args.file}: refused: {e}", file=sys.stderr)
    except (dvips.ParseError, mapping.MappingError, rewrite.RewriteError, OSError) as e:
        print(f"psfix: {e}", file=sys.stderr)
    return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
