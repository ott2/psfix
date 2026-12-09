"""psfix command line.

    psfix fonts FILE.ps [--map M.toml ...] [--write-map OUT.toml]

Exit status: 0 done; 1 done, but some fonts are unsure or unnamed;
2 refused (not dvips output, no bitmap fonts) or error.
"""

from __future__ import annotations

import argparse
import textwrap
import sys
from pathlib import Path

from . import __version__, dvips, mapping, naming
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


def report(dvi: dvips.DvipsFile, names: list[Naming], out=None) -> None:
    out = out or sys.stdout
    counts = {k: sum(n.status == k for n in names) for k in ("sure", "weak", "none", "keep")}
    what = ", ".join(f"{v} {k}" for k, v in counts.items() if v)
    print(f"{dvi.path.name if dvi.path else 'input'}: {dvi.creator or 'unknown creator'}, "
          f"{dvi.resolution[0]} dpi, {len(names)} bitmap fonts: {what}", file=out)
    rows = [(n.font.key, n.status + ("*" if n.accepted else ""), describe(n), n.source,
             str(len(n.font.glyphs)), chars(n.font), n.reason)
            for n in naming.least_certain_first(names)]
    head = ("font", "status", "name", "from", "n", "characters", "evidence")
    widths = [max(len(r[i]) for r in rows + [head]) for i in range(6)]
    for r in [head] + rows:
        print("  " + "  ".join(c.ljust(w) for c, w in zip(r, widths)) + "  " + r[6], file=out)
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
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except dvips.NotDvipsError as e:
        print(f"psfix: {args.file}: refused: {e}", file=sys.stderr)
    except (dvips.ParseError, mapping.MappingError, OSError) as e:
        print(f"psfix: {e}", file=sys.stderr)
    return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
