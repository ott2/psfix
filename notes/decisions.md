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
