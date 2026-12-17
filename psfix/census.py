"""A census of the PostScript files in an archive: what each holds, and
which ones need a human.

    psfix census DIR_OR_FILE ... [-o files.tsv] [--fonts fonts.tsv] [--quick]

One row per file, tab-separated, with a header line.  The ``next`` column
says what to do with the file:

- ``fix``: `psfix fix` handles it with nothing to check;
- ``look``: some fonts are guesses worth a look, or stay bitmaps for doubt
  (the ``look`` column counts them);
- ``guess`` (``--quick`` only): some fonts lack dvips's name comments, so
  psfix would have to guess them;
- ``skip``: not dvips output, no bitmap fonts, or the same PostScript as
  a file listed before it (gzipped or not): nothing for psfix to do;
- ``error``: the file could not be read.

By default every font is named as `psfix fonts` would, which takes a few
seconds per document (more the first time a font is drawn).  ``--quick``
only reads the files.  Each row is written as soon as its file is done;
with ``--resume`` a census writes only the files its output lacks, so an
interrupted run can be continued.

Files are read as data, never executed.
"""

from __future__ import annotations

import gzip
import hashlib
import sys
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from . import cli, dvips, mapping, naming, pages, rewrite

SUFFIXES = (".ps", ".eps", ".ps.gz", ".eps.gz")
NEXT = ("look", "guess", "fix", "skip", "error")     # the summary's order


@dataclass
class FileRow:
    path: str
    next: str = ""
    look: int | str = ""         # fonts to look at: guesses worth a look, and kept for doubt
    kind: str = ""               # dvips, not dvips, not PostScript, no bitmap fonts, duplicate, error
    dvips: str = ""              # dvips version
    dpi: int | str = ""
    pages: int | str = ""
    reversed: str = ""           # "yes" if dvips -r wrote the pages last first
    fonts: int | str = ""        # bitmap fonts
    commented: int | str = ""    # ... named by DVIPSBitmapFont comments
    figure: int | str = ""       # ... inside embedded figures
    sure: int | str = ""
    weak: int | str = ""
    none: int | str = ""
    keep: int | str = ""         # kept by a mapping file
    replaced: int | str = ""     # by fix's default
    close_calls: int | str = ""  # replaced on a close call between fonts that draw alike
    seconds: float | str = ""
    note: str = ""
    sha1: str = ""               # of the PostScript (decompressed), to find copies


@dataclass
class FontRow:
    path: str
    font: str
    scope: str = ""              # "" in the document; else the embedded figure or section
    n: int = 0                   # characters used
    chars: str = ""
    comment: str = ""            # dvips's name for it, "cmr10 10pt"
    status: str = ""             # sure, weak, none, keep
    name: str = ""
    size_pt: str = ""
    fit: str = ""                # mean ink difference of the best rendering (0 = identical)
    doubt: str = ""              # variant, identity
    fix: str = ""                # replaced, or why it stays a bitmap
    reason: str = ""


FILE_FIELDS = [f.name for f in fields(FileRow)]
FONT_FIELDS = [f.name for f in fields(FontRow)]


def find_files(paths: list[Path], any_name: bool = False) -> list[Path]:
    """The PostScript files in ``paths`` (files, or directories searched
    recursively), in sorted order.  With ``any_name``, every file whose
    first bytes say PostScript (or gzip holding PostScript)."""
    out: list[Path] = []
    seen: set[Path] = set()
    for p in paths:
        found = sorted(q for q in p.rglob("*") if q.is_file()) if p.is_dir() else [p]
        for q in found:
            if q in seen:
                continue
            if p == q or q.name.lower().endswith(SUFFIXES) or (any_name and _looks_like_ps(q)):
                out.append(q)
                seen.add(q)
    return out


def _looks_like_ps(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            head = f.read(2)
            if head == b"\x1f\x8b":
                f.seek(0)
                with gzip.open(f) as g:
                    head = g.read(2)
    except (OSError, EOFError, gzip.BadGzipFile):
        return False
    return head == b"%!"


def _clean(text: str) -> str:
    return " ".join(str(text).split())


def census_file(path: Path, *, quick: bool = False, maps: list[Path] = (),
                seen: dict[str, str] | None = None) -> tuple[FileRow, list[FontRow]]:
    """One file's row, and its fonts' rows.  ``seen`` maps the sha1 of
    files already counted to their paths; a copy of one is skipped."""
    row = FileRow(str(path))
    start = time.monotonic()
    try:
        data = path.read_bytes()
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        row.sha1 = hashlib.sha1(data).hexdigest()[:16]
        if seen is not None:
            if row.sha1 in seen:
                row.kind, row.next, row.note = "duplicate", "skip", f"same as {seen[row.sha1]}"
                return row, []
            seen[row.sha1] = str(path)
        dvi = dvips.parse(data, path)
    except dvips.NotDvipsError as e:
        row.kind, row.next, row.note = e.kind, "skip", _clean(e)
        row.dvips = dvips.dvips_version(e.creator)
        return row, []
    except (dvips.ParseError, OSError, EOFError, gzip.BadGzipFile) as e:
        row.kind, row.next, row.note = "error", "error", _clean(e)
        return row, []
    row.kind = "dvips"
    row.dvips = dvips.dvips_version(dvi.creator) or "?"
    row.dpi = dvi.resolution[0]
    row.pages = pages.count(dvi.data)
    row.reversed = "yes" if pages.reversed_order(dvi.data) else ""
    row.fonts = len(dvi.fonts)
    row.commented = sum(f.comment is not None for f in dvi.fonts)
    row.figure = sum(bool(f.scope) for f in dvi.fonts)
    font_rows = {f.key: FontRow(str(path), f.id, f.scope, len(f.glyphs), cli.chars(f),
                                f"{f.comment.tfm} {f.comment.size_pt:g}pt" if f.comment else "")
                 for f in dvi.fonts}
    if quick:
        row.next = "fix" if row.commented == row.fonts else "guess"
        row.seconds = round(time.monotonic() - start, 1)
        return row, list(font_rows.values())
    try:
        m = mapping.load(path, list(maps))
        names = naming.name_fonts(dvi, m, shapes=True, accept_weak=False, use_comments=True)
        decisions = rewrite.decide(dvi, names)
    except Exception as e:   # one bad file must not stop a census of thousands
        row.next, row.note = "error", _clean(f"{type(e).__name__}: {e}")
        row.seconds = round(time.monotonic() - start, 1)
        return row, list(font_rows.values())
    o = rewrite.outcome(decisions)
    for k in ("sure", "weak", "none", "keep"):
        setattr(row, k, sum(n.status == k for n in names))
    row.replaced, row.close_calls, row.look = len(o.replaced), len(o.variants), len(o.unsure)
    row.next = "look" if o.unsure else "fix"
    if row.reversed:
        row.note = "pages last first (fix reorders them)"
    for d in decisions:
        n, fr = d.naming, font_rows[d.font.key]
        fr.status = n.status + ("*" if n.accepted else "")
        if n.cand is not None:
            fr.name, fr.size_pt = n.cand.name + f" @ {n.cand.mag:.4g}X", f"{n.cand.size_pt:.4g}"
        ranked = n.match.ranked + n.match.alike if n.match is not None else []
        fit = next((s.fit for s in ranked if s.cand == n.cand and s.fit is not None), None)
        if fit is not None:    # of the font named (fix may take a common one over the best guess)
            fr.fit = f"{fit:.3f}"
        fr.doubt = n.match.doubt if n.match is not None and n.status != "sure" else ""
        fr.fix = "replaced" + (" (guess worth a look)" if d in o.check else "") if d.replaced \
            else _clean(d.kept)
        fr.reason = _clean(n.reason)
    row.seconds = round(time.monotonic() - start, 1)
    return row, list(font_rows.values())


def _tsv(values) -> str:
    return "\t".join(_clean(v) for v in values) + "\n"


def _read_tsv(path: Path) -> list[dict[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines:
        return []
    head = lines[0].split("\t")
    return [dict(zip(head, line.split("\t"))) for line in lines[1:] if line]


class _Sink:
    """A TSV output: a file (appended to when resuming) or a stream."""

    def __init__(self, target, header: list[str], resume: bool):
        if isinstance(target, Path):
            new = not (resume and target.exists() and target.stat().st_size)
            self.f = target.open("w" if new else "a", encoding="utf-8")
            self.close = self.f.close
        else:
            new, self.f, self.close = True, target, lambda: None
        if new:
            self.f.write(_tsv(header))

    def write(self, values) -> None:
        self.f.write(_tsv(values))
        self.f.flush()


def summary(rows: list[dict[str, str]], top: int = 15) -> str:
    """Totals over the census, and the files with most to look at."""
    def num(r, k):
        return int(r[k]) if r.get(k, "").isdigit() else 0
    by_next: dict[str, int] = {}
    for r in rows:
        by_next[r["next"]] = by_next.get(r["next"], 0) + 1
    dv = [r for r in rows if r["kind"] == "dvips"]
    order = {k: i for i, k in enumerate(NEXT)}
    lines = [f"{len(rows)} files: " + ", ".join(
        f"{v} {k}" for k, v in sorted(by_next.items(), key=lambda x: order.get(x[0], len(order))))]
    kinds: dict[str, int] = {}
    for r in rows:
        if r["kind"] != "dvips":
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    if kinds:
        lines.append("  not for psfix: " + ", ".join(f"{v} {k}" for k, v in sorted(kinds.items())))
    if dv:
        fonts = sum(num(r, "fonts") for r in dv)
        lines.append(f"  dvips files: {len(dv)}, with {fonts} bitmap fonts, "
                     f"{sum(num(r, 'commented') for r in dv)} named by dvips's comments, "
                     f"{sum(num(r, 'figure') for r in dv)} in embedded figures; "
                     f"{sum(bool(r['reversed']) for r in dv)} with pages last first")
        named = [r for r in dv if r.get("sure", "") != ""]
        if named:
            parts = [f"{sum(num(r, k) for r in named)} {k}" for k in ("sure", "weak", "none", "keep")]
            lines.append(f"  named ({len(named)} files): " + ", ".join(parts)
                         + f"; fix replaces {sum(num(r, 'replaced') for r in named)}, "
                           f"{sum(num(r, 'look') for r in named)} to look at")
    worst = sorted((r for r in dv if num(r, "look")), key=lambda r: (-num(r, "look"), r["path"]))[:top]
    if worst:
        lines.append("files with most to look at (psfix fonts FILE for details):")
        lines += [f"  {num(r, 'look'):3}  {r['path']}" for r in worst]
    guess = sorted((r for r in dv if r["next"] == "guess"),
                   key=lambda r: (-(num(r, "fonts") - num(r, "commented")), r["path"]))[:top]
    if guess:
        lines.append("files with most fonts to guess:")
        lines += [f"  {num(r, 'fonts') - num(r, 'commented'):3}  {r['path']}" for r in guess]
    return "\n".join(lines)


def run(paths: list[Path], *, out: Path | None = None, fonts_out: Path | None = None,
        quick: bool = False, maps: list[Path] = (), resume: bool = False,
        any_name: bool = False, progress=sys.stderr, stdout=sys.stdout) -> list[dict[str, str]]:
    """Take the census; write the rows; return all rows (with those resumed)."""
    files = find_files(paths, any_name)
    done: list[dict[str, str]] = _read_tsv(out) if resume and out and out.exists() else []
    seen = {r["path"] for r in done}
    todo = [p for p in files if str(p) not in seen]
    sink = _Sink(out if out else stdout, FILE_FIELDS, resume)
    font_sink = _Sink(fonts_out, FONT_FIELDS, resume) if fonts_out else None
    rows = list(done)
    seen = {r["sha1"]: r["path"] for r in reversed(done) if r.get("sha1") and r["kind"] != "duplicate"}
    try:
        for i, p in enumerate(todo, 1):
            row, font_rows = census_file(p, quick=quick, maps=maps, seen=seen)
            sink.write(asdict(row).values())
            if font_sink:
                for fr in font_rows:
                    font_sink.write(asdict(fr).values())
            rows.append({k: _clean(v) for k, v in asdict(row).items()})
            if progress:
                extra = f" ({row.look} to look at)" if row.look else ""
                print(f"[{i}/{len(todo)}] {p}: {row.next}{extra}", file=progress, flush=True)
    finally:
        sink.close()
        if font_sink:
            font_sink.close()
    return rows
