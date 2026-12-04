# Design decisions

Each entry: date, who decided, what, and why.

## 4 Dec 2026

- **Read glyph metrics from the file, don't run it** (Claude, default).
  pkfix-helper finds character widths by running the document in
  Ghostscript.  The same numbers are in the file as data: the five bytes
  after each bitmap.  Reading them avoids executing untrusted
  PostScript, needs no Ghostscript for analysis, and also yields the
  bitmaps and ink boxes.  See `notes/prior-art.md`.
- **Standard library only, Python ≥ 3.11** (Claude, default).  `tomllib`
  (3.11) reads the mapping files.  No third-party packages so far.  The
  raster library question stays open for Phase 2.
- **Tests use `unittest`** (Claude, default).  pytest is not installed,
  and `python3 -m unittest discover -s tests -t .` needs nothing extra.
  Fixtures are small synthetic files built in `tests/fixtures.py`.
- **TFMs are found with `kpsewhich -no-mktex=tfm`** (Claude, default), so
  that psfix never triggers font generation as a side effect.
- **psfix rewrites the PostScript itself** (Andras).  It writes a small
  DVI file per font, runs dvips on it, and splices in the Type 1 fonts,
  as pkfix does, but in fresh code.  pkfix is not a runtime dependency.
  Why: self-contained, MIT-clean, and psfix controls merging, kept
  bitmaps, and fonts in figures and sections.
- **Substitute only on good evidence** (Andras).  "The tool should aim
  to output a useful document always."  A font that nothing fits stays
  a bitmap.  A font with good evidence is substituted.  Weak evidence is
  flagged.  Claude's reading, to be confirmed: a weakly matched font is
  kept as a bitmap by default, with the best guess written into the
  starter map, so one edit accepts it; `--accept-weak` substitutes
  them all.
- **Command line: subcommands `fonts`, `fix`, `sheet`**, with the TOML
  mapping files as in `notes/phase1-proposal.md` (Andras).
