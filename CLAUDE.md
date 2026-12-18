# psfix — readable PDFs from old TeX PostScript

Old technical reports survive as PostScript made by dvips, with the TeX
fonts embedded as low-resolution bitmaps (PK fonts as Type 3).  Run
through a plain `ps2pdf`, they give PDFs that look terrible on screen.
psfix should name each bitmap font (cmr10 at 1.2X, msbm7, ...) so that
the PDF can use the vector Type 1 fonts instead.  It should check its own
result, and show a human only the few fonts it is unsure of.

This is a **fresh Python implementation**, meant for release as free
software under the MIT licence (`LICENSE`).  It is not a translation of
the existing tools.

Status (18 Dec 2026): `psfix fonts`, `fix` and `census` work (Phase 1
and most of Phase 2's matching); see `README.md` and `notes/`.  This
file began as the hand-off from the `~/bib` project, where the need
arose.  The repository is on GitHub (`ott2/psfix`), and psfix has been
on PyPI since 0.1.0 (18 Dec 2026, Andras's upload).  0.1.0 has no
GitHub Release: it predates `release.yml`, so 0.1.1 will be the first.
Tracked files are public there: keep corpus contents, scratch output
and LPPL code out of them.

## Prior art: read it for ideas, don't copy it

- **pkfix**, by Heiko Oberdiek (Perl, LPPL 1.3), installed at
  `/opt/homebrew/bin/pkfix`.  It rewrites a dvips file so that its bitmap
  fonts are replaced by references to Type 1 fonts.  It needs to know
  each font's name.  Newer dvips writes the name in a
  `%DVIPSBitmapFont: Fa cmr10 10 1` comment; older dvips does not.
- **pkfix-helper**, by Scott Pakin (Perl, LPPL 1.3c, version 1.6 of
  2020), installed at `/opt/homebrew/bin/pkfix-helper`.  The TeX Live
  2026 copy is the same as the 2020 one.  For old files that lack the
  comments, it guesses each font by comparing the document's character
  widths with the TFM widths of candidate fonts.  It writes the names in,
  so that pkfix can run.  It can also write a contact sheet (`--ps`,
  `--tex`) comparing the old glyphs with the proposed fonts.
  - A copy and Andras's TFM-width cache are in `scratch/`, which is
    untracked.  Don't commit them: they are LPPL code and generated data.
- Both are LPPL.  So psfix must not contain their code, translated or
  not.  Reading them to understand the approach is fine.  The README
  should acknowledge both authors, and Andras's scripts too, as the
  inspiration.

### Andras's workflow (his own scripts)

These were tracked in `reference/` until 17 Dec 2026.  They were
removed once psfix replaced them, and their lessons are recorded in the
notes (see `notes/decisions.md`).  They are still in the git history.

- `pkfixh FILE.ps [-f Fa=cmr10@1.2X ...]` runs pkfix-helper (with the
  cache, and `PERL_HASH_SEED=0` for runs that repeat exactly), then
  pkfix, then ps2pdf.
- `pkfixhprob` does the same, and also builds the contact sheet: old
  glyphs (`old.ps` → `old.pdf`) beside the chosen fonts (`new.tex` →
  pdftex).  Scanning this sheet is how problems are caught.  They are
  usually in fonts used for only a few symbols, where width matching
  can't decide.
- `pkf FILE.ps` is for files whose dvips did write the
  `DVIPSBitmapFont` comments.  It builds the `-f` arguments from them,
  snapping the magnification to 1.0, 1.1 or 1.2.
- `pkfix-helper.diff` was Andras's 2017 patch.  It no longer applies to
  1.6 (all three hunks fail).  Its changes were design input:
  - Snap scales to standard magsteps (1.0, 1.095, 1.2, 1.44, 1.728,
    2.074, 2.488) before falling back to multiples of 0.1.
  - Warn of a poor match at a mismatch of 0.6, not 1.0.
  - Give the contact sheet defaults, so an unmatched font doesn't
    break it.
- `pkfix-helper-example.txt` listed the overrides Andras needed in
  practice: a catalogue of failure modes.  Each item should become a
  test case or a rule.  `notes/failure-modes.md` restates the catalogue
  and gives psfix's status on each item.  For example:
  - footnote daggers and stars matched as cmr6, cmtt8 or cmex10
    instead of cmsy;
  - ≤ in cmmi read as ⊊ in msbm;
  - slanted, small-caps and bold-extended fonts not recognised, or
    chosen one size too large;
  - blackboard bold (bbm, msbm) at odd magnifications;
  - Cyrillic (wncyr) fonts;
  - `-k Fa`, which keeps a font as a bitmap when nothing fits.

## Design direction (agreed in outline, details open)

1. **Phase 1: replace the pipeline.** One command that:
   - reads the dvips file;
   - names every bitmap font, taking the `DVIPSBitmapFont` comments when
     they are there, and guessing with the magstep snapping when not;
   - writes the PostScript with the names in, then the PDF.

   Mappings and overrides go in a small data file (TOML), per document
   or per report series, instead of on the command line.  The contact
   sheet is generated too, sorted so the least certain fonts come first.
2. **Phase 2: better matching and automatic checking.**
   - Compare glyph *images*, not just widths.  Render candidate fonts at
     the document's resolution; the `TeXDict begin ... 600 600` line
     gives the resolution.  If the original PK fonts were made by
     Metafont in a mode that can be reproduced, the bitmaps may match
     exactly, and a hash lookup would settle most fonts.  That is a
     hypothesis to test, not a fact.
   - Check the result by rendering each page of the original and of the
     new PDF at the same resolution and comparing them.  Only pages
     that differ need a human.
3. **Later, maybe:** repair existing PDFs that contain dvips bitmap
   fonts, where no PostScript survives.  In `~/bib/papers`, 38 PDFs
   contain Type 3 fonts.  Not all of those are dvips bitmaps.

Whether pkfix's own rewriting step is reimplemented, or kept as an
external tool in Phase 1, is open.  Keeping it is the quicker start;
reimplementing it makes psfix self-contained.  Ask Andras before
settling this.

## Test corpus (private: never commit, never copy into the repo)

These are Andras's private copies, held in the `~/bib` project.  Refer
to them by path, or symlink them into `corpus/`, which is gitignored.
Release tests need fixtures that can be shared: make them locally
(TeX → dvips; remove the `DVIPSBitmapFont` comments to imitate an old
dvips), or use freely licensed files.

| File | Creator | Font comments | Resolution |
|---|---|---|---|
| `~/bib/papers/TUB-Math-350-1993.ps.gz` | dvips 5.495 | no | 300 |
| `~/bib/papers/TUB-Math-550-1997.ps.gz` | dvipsk 5.58f | no | 600 |
| `~/bib/papers/UU-CS-1996-02.ps` | dvips 5.58 (with idraw figures) | no | 600 |
| `~/bib/papers/85-663.ps` | Digipaper tc2ps (not dvips) | no | n/a |
| `~/bib/papers/RUU-CS-1992-12.ps` (was `inbox/1992-12.ps.gz`) | dvips 5.519 | no | 600 |
| `~/bib/papers/UU-CS-1997-31.ps` (was `inbox/1997-31.ps.gz`) | dvips 5.58 | no | 600 |
| `~/bib/inbox/Report-609-1998.ps.gz` | dvips(k) 5.86 | yes (15) | 600 |
| `~/bib/inbox/Report-611-1998.ps.gz` | dvips(k) 5.86 | yes (22) | 600 |

- The old inbox `1992-12` and `1997-31` files were plain PostScript,
  despite the `.gz` in their names.
- The inbox files may be filed into `~/bib/papers/` at any time, under
  other names.  Look there if they have gone.
- `85-663.ps` is not dvips output.  It is a test that psfix refuses
  cleanly.
- `corpus/psfix.zip` (added by Andras 4 Dec 2026; moved from the repo root),
  extracted to `corpus/zip/`: 79 dvips files (dvips 5.4 to 5.86), each
  with `NAME.pkfixh` or `NAME.pdf.pkfixh`, the pkfixh/pkfixhprob command
  Andras used, with his `-f` and `-k` overrides.  `fasc5a.pkfixh` is
  notes, not a command.
  - **The overrides are hints, not ground truth** (Andras).  Some were
    close calls made by eye (one, 1996-02 `Fb`, was overturned by pixel
    comparison: see `notes/matching.md`).  `-k` often means "could not
    identify it", so a good name there is a gain, not an error.  Score
    psfix against them as: agrees / disagrees (settle by rendering
    evidence) / psfix names a font Andras kept.  Only DVIPSBitmapFont
    comments are ground truth.
  - The zip was updated the same day with five `.ps.gz` files for the
    option files that lacked PostScript; they are decompressed beside
    them in `corpus/zip/`.
  - `1996-02.ps` is byte-identical to `UU-CS-1996-02.ps`.
  - `fasc6a.ps` (dvips 5.98) has `DVIPSBitmapFont` comments for all 66
    fonts (chess, Devanagari, Arabic, Tamil, Thai among them), but
    `fasc6a.pkfixh` does not fit it: its font ids map to different fonts.
    Inference: the options (Feb 2015) were for an earlier version of the
    file (Sep 2015).  Use the comments as the truth for fasc6a.
    `fasc6a.pdf` (pkfixh output from the earlier PS, 2017; 14 Type 3
    fonts left) and `fasc6a-20150923.pdf` (2022; 15 left) are in
    `corpus/pdf/`: kept for the later "repair
    existing PDFs" phase, not used in Phase 1.
  - `fasc5a-20190911.ps` is dvips 5.98 without comments.

## Security: PostScript is a program

Never interpret a PostScript file without `-dSAFER`.  It is the default
in Ghostscript 9.50 and later; pass it explicitly anyway.  Do the same
for every Ghostscript call psfix makes.  psfix's own parsing should read
the file as data, never execute it.  Run any Python that reads
downloaded files with `-I`.

## Environment (checked 4 Dec 2026)

- Python 3.15 (`/opt/homebrew/bin/python3`); `uv` is not installed.
- Ghostscript (`gs`, `ps2pdf`), `pdffonts`, `pdfinfo`, `pdftex`,
  `dvips`, `mktexpk`, `kpsewhich` and `tesseract` are under
  `/opt/homebrew/bin`, from TeX Live 2026 via Homebrew.
- Keep the dependencies few, and prefer the standard library.  Choosing
  a raster and image library (Pillow, numpy, or nothing) is a Phase 2
  decision; record it.

## Working conventions (Andras's, carried over from `~/bib`)

- **Commit after each coherent step, without waiting to be asked.**
  Write the message to `.gitcommit.txt`, confirm it was written, then
  `git commit -F .gitcommit.txt -- <paths>`.  Never write the message
  and commit in the same parallel batch.  Push to GitHub only when
  Andras asks.  End messages with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- **Releasing** follows `notes/releasing.md`, as for the sibling projects
  (`../isabelle-block`):
  - between releases the version ends in `.dev0`;
  - the release notes are the version-bump commit's message;
  - build before tagging;
  - a tag push publishes the GitHub Release via
    `.github/workflows/release.yml`.  Keep that file mechanism-identical
    to the siblings' copies, so that only the Release title differs.

  When Andras asks for a release, Claude does all of it through the tag
  push and the GitHub Release; a release request covers its pushes.
  The PyPI upload (`twine upload -r pypi-psfix`) is Andras's alone:
  never upload to PyPI.
- Scratch files go in `scratch/` (gitignored), never `/tmp`.
- Every recurring step becomes a feature of the tool, with a test, not
  a scratch script.  Tests run offline.
- Don't use long heredocs or shell chains: write a file, then run it
  with a short command.
- State only what a source or a run was seen to show, and label
  inferences as inferences.
- Design decisions go in `notes/decisions.md`, dated, with who decided
  and why.  Ideas for later go in `notes/improvements.md`.
- Ask Andras only about choices that could reasonably go either way.
  Settle the rest on sensible defaults, and report them.

## Relation to `~/bib`

`~/bib` (Andras's bibliography; its PDFs are in `~/bib/papers`) is the
first user.  There, PostScript is kept in the form it arrived.  Once
psfix works, a PDF made by psfix would be filed beside it as a derived
file.  That filing convention is for `~/bib` to decide.  Don't edit
`~/bib` from here: things for it go to Andras.

## First steps

1. Read pkfix and pkfix-helper, and write up the algorithms in
   `notes/prior-art.md`, in your own words.
2. Run the existing pipeline (Andras's `pkfixh`, with its paths fixed
   in a scratch copy) on the corpus.  Record per file:
   - which fonts are named by comments;
   - which are guessed, and how confidently;
   - which go wrong.

   This is the baseline psfix has to beat.
3. Propose the Phase 1 command-line interface and mapping-file format
   to Andras, then build it with tests.
