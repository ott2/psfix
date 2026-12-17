# psfix

Turn PostScript from old versions of dvips, which embed TeX fonts as
low-resolution bitmaps, into PDFs that use the scalable Type 1 fonts.

Technical reports and preprints from before about 2000 often survive only
as such PostScript.  Older dvips did not record which font each bitmap
came from, so psfix works it out: from the character widths, and by
drawing the candidate fonts and comparing them with the bitmaps.  It
says how sure it is, and shows a human only the fonts it is unsure of.

Alpha: it works on the author's collection of reports, but the command
line and the output may still change.  MIT licence.

## Installing

    pipx install psfix        # or: pip install psfix

psfix needs no Python packages, but it does need, on the PATH:

- Python 3.11 or later;
- TeX Live, with `kpsewhich` and Metafont (`mf`), for the fonts' metrics,
  sources and Type 1 files (a full installation finds the most fonts);
- Ghostscript (`gs`), to write the PDF.

It was developed on macOS (TeX Live 2026 and Ghostscript from Homebrew).
Linux should work but has not been tried on real documents.

psfix reads the PostScript as data and never runs it itself.  Only
Ghostscript runs it, and always with `-dSAFER`.

**Ghostscript 9.50 or later** is required: that release reworked
`-dSAFER`, which psfix passes on every call.  Use the **latest release**
if you can.  `psfix fix` hands Ghostscript the untrusted PostScript, and
releases since 9.50 keep fixing ways round `-dSAFER` (10.03.1 and 10.04.0
tightened it further; see the [Ghostscript
news](https://ghostscript.readthedocs.io/en/latest/News.html)).  psfix
was developed with 10.08.0.  `psfix fonts` uses Ghostscript only to draw
fonts that have no Metafont source, from TeX Live's own Type 1 files.

## Naming the fonts

    psfix fonts FILE.ps [--map M.toml ...] [--write-map OUT.toml]

lists every bitmap font with the name psfix gives it, where the name came
from (a mapping file, dvips's own comment, or a guess), and how sure it
is, least certain first.  Guesses use the character widths and ink boxes
against the common TeX fonts (Computer Modern, AMS, LaTeX, ...), and,
for fonts those leave in doubt, against every font in the TeX
installation that has a Metafont source or a Type 1 version (about
6000: a profile of their metrics is built once, in the cache, from the
installation's file lists).  Then they compare glyph shapes with
renderings by Metafont (or Ghostscript, for fonts with only a Type 1
version), cached under `~/.cache/psfix`.  A font is "sure" when the
substitution will look right: the best candidate's shapes match and no
different-looking candidate fits nearly as well.  A font left in doubt
is weighed again against the rest of the document: a size or family
that none of its sure fonts uses is less likely (a dagger in a 10pt
paper is cmsy at 10, 8, 7 or 5 points).  Where two fonts at the same
size draw the characters alike, the one the document already uses is
named, so the PDF has fewer fonts.  A weak guess says what kind of
doubt it is in: a *variant* (the rival draws the characters alike, as
far as the original shows: cmr6 against cmr5 at 1.095X) or *identity*
(the rival draws something else, a centred dot against an asterisk), and
what `fix` will do with it (`weak*` when it replaces it).  Where a font stays a bitmap for
a known reason (a font with no Type 1 version, such as blackboard bold
bbm or chess; a font that is not in TeX Live; an overlay font), the
report says why, from a table shipped with psfix
(`psfix/explanations.toml`).

`--write-map` writes a starter mapping file (TOML): sure fonts set, weak
guesses commented out.  Edit it, save it as `FILE.psfix.toml` beside the
input (for `foo.ps` or `foo.ps.gz`: `foo.psfix.toml`), and rerun.  Files
given with `--map` (for a whole series of reports, say) are read first,
and later ones override earlier ones:

```toml
[fonts]
Fv = "cmr17 @ 20.74pt"     # exact name and size
Fu = "cmsy10 @ 1.2X"       # name and magnification
Ft = "cmsy*"               # family: psfix picks the font and size
Fq = "cmsl10 | cmr10"      # choose between these only
Fa = "keep"                # leave as a bitmap
"doc1/Fa" = "cmr8"         # a font inside an embedded figure

[candidates]
include = ["wncyr*"]       # TFM name patterns to consider as well
exclude = ["icm*"]         # never consider these
magnifications = [1.0, 1.095]   # treat these as the likeliest
```

## Making the PDF

    psfix fix FILE.ps [-o OUT.pdf] [--ps OUT.ps] [--map M.toml ...] [--accept-weak]

names the fonts as `psfix fonts` does, replaces them by their Type 1
versions from TeX Live, and runs Ghostscript (`-dSAFER`) to write the
PDF (default `FILE.pdf` in the current directory; an existing file is
not overwritten without `--force`).  Each replaced font keeps the
original document's character widths, so the layout is unchanged.

Sure fonts are always replaced.  A weak font is replaced when a font
from psfix's default candidates (or of a family the document already
uses) draws its characters and fits nearly as well as the best guess:
the best guess if it is such a font, else the best such font.  It stays
a bitmap when no candidate draws its characters, or when only unusual
fonts (Devanagari, chess, Polish Computer Modern, ...) do.
`--accept-weak` replaces every weak font by its best guess;
`--sure-only` keeps them all.  `fix` lists the guesses worth a look
(identity doubts) and every font kept as a bitmap, with the reason
(also: no Type 1 version, inside an embedded figure).  `--ps` keeps the rewritten
PostScript too.  Pages that `dvips -r` wrote last first (the header
says `%%Pages: N -1`) are put in reading order, unless `--keep-order`.
Exit status: 0 nothing to check, 1 some fonts kept as bitmaps for doubt
or replaced on a guess worth a look, 2 error.

## Surveying a collection

    psfix census DIR_OR_FILE ... [-o FILES.tsv] [--fonts FONTS.tsv] [--quick] [--resume]

reads every `*.ps` and `*.eps` file (gzipped or not) under the
directories given, and writes one tab-separated row per file.  Each row
gives the dvips version, resolution, pages, bitmap fonts, fonts named by
dvips's comments, and fonts in embedded figures.  After naming the fonts
as `psfix fonts` does, it adds counts of sure, weak and unnamed fonts,
what `fix` would replace, and how many fonts need a look.  The `next`
column says what to do with the file:

- `fix`: `psfix fix` handles it with nothing to check;
- `look`: some fonts are guesses worth a look, or stay bitmaps for
  doubt;
- `skip`: not dvips output, no bitmap fonts, or a copy of a file listed
  before it (compared after decompressing);
- `error`: unreadable.

`--fonts` writes one row per bitmap font as well: its characters, dvips's
name for it if any, psfix's name, how well the rendering fits, the kind
of doubt, and what `fix` does with it.  A summary at the end lists the
files with most to look at.

Naming takes a few seconds per document, more the first time a font is
drawn.  `--quick` only reads the files, and marks those needing guesses
as `guess`.  Rows are written as each file is done, so an interrupted
census can be continued with `--resume`.  `--any-name` also reads files
with other names that start as PostScript.  A mapping file beside a
document (`FILE.psfix.toml`) is used, so a document settled by one is
marked `fix`.

## Acknowledgements

psfix is a new implementation, inspired by:

- **pkfix**, by Heiko Oberdiek;
- **pkfix-helper**, by Scott Pakin;
- Andras Salamon's wrapper scripts and his notes on the fonts they got
  wrong (see [notes/failure-modes.md](https://github.com/ott2/psfix/blob/main/notes/failure-modes.md)).

pkfix and pkfix-helper are distributed with TeX Live under the LaTeX
Project Public License.  psfix contains no code from them.

How psfix matches fonts, and why, is written up in
[notes/](https://github.com/ott2/psfix/blob/main/notes):
`matching.md` (the evidence and how it is weighed) and `decisions.md`
(the design decisions, dated).
