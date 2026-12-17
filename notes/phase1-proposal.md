# Phase 1 proposal: command line and mapping file

Draft for Andras, 4 Dec 2026.  Nothing here is built yet beyond the
readers in `psfix/dvips.py` and `psfix/tfm.py`.

## Commands

```
psfix fonts FILE.ps [--map M.toml ...] [--write-map OUT.toml]
psfix fix   FILE.ps [-o OUT.pdf] [--ps OUT.ps] [--map M.toml ...] [--sheet SHEET.pdf]
psfix sheet FILE.ps [-o SHEET.pdf] [--map M.toml ...]
```

- `fonts` analyses only and writes nothing unless asked.  It prints one
  line per bitmap font: id, characters used, chosen name and size,
  where the name came from (comment, map, guess), confidence, and the
  best rival of a different shape.  The least certain come first.
  `--write-map` writes a starter TOML with every font filled in and the
  unsure ones marked, ready to edit.
- `fix` does the whole job: names the fonts, rewrites the PostScript, and
  runs Ghostscript (`-dSAFER`) to make the PDF.  `--ps` keeps the
  rewritten PostScript.  The default output is `FILE.pdf` in the current
  directory, as `ps2pdf` does.
- `sheet` makes the contact sheet as a PDF: for each font, the original
  bitmaps above the chosen font's glyphs, character by character, least
  certain fonts first, with the runner-up shown for unsure ones.
- `.ps.gz` input is read directly.  Exit codes: 0 done; 1 done, but some
  fonts unsure; 2 refused (not dvips output, no bitmap fonts) or error.
- Phase 2 would add `psfix check FILE.ps OUT.pdf` (page comparison).

## Mapping files

TOML.  Two kinds, same format:

- **Per document**: `FILE.psfix.toml`, found automatically beside the
  input (`foo.ps` or `foo.ps.gz` → `foo.psfix.toml`), or given with
  `--map`.
- **Per series**: given with `--map`, for a run of reports from one site.
  These can't name font ids (they differ per document), so they carry
  candidate preferences.

Later files override earlier ones; the per-document file is read last.

```toml
# foo.psfix.toml
[fonts]
Fv = "cmr17 @ 20.74pt"     # exact name and size
Fu = "cmsy10 @ 1.2X"       # name and magnification
Ft = "cmsy*"               # family: psfix picks the size
Fq = "cmsl10 | cmr10"      # choose between these only
Fa = "keep"                # leave as a bitmap
"doc1/Fa" = "cmr8"         # a font inside an included figure

[candidates]               # also allowed in series files
include = ["wncyr*", "bbm*"]
exclude = ["cmdunh*", "icm*"]
magnifications = [1.0, 1.095]   # prefer these (an 11pt series, say)
```

`psfix fonts --write-map` writes this format, with a comment on each
line giving the confidence and rival, so that checking the sheet and
editing one line is the whole correction loop.

## Naming the fonts

1. A `[fonts]` entry wins.
2. Else a `DVIPSBitmapFont` comment, with the size snapped to a standard
   magstep when within 0.5% (what Andras's `pkf` script does).
3. Else the matcher, as tried in `notes/matching.md`: integer
   escapements plus ink boxes against every TFM in TeX's font
   directories at the standard magsteps, then multiples of 0.1.
   Confidence is the margin to the best rival of a different shape.
   Metric twins (cmr/cmsl, cmbx/cmbxsl) count as unsure until Phase 2
   compares shapes.
4. A font that nothing fits stays a bitmap, and is reported.

## Rewriting

See the open question below.  Either way the result is PostScript
whose bitmap fonts are replaced by Type 1 fonts from TeX Live's dvips
map, and then a PDF by `gs -dSAFER`.
