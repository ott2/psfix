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
- **Scoring is statistical** (Andras, agreed by Claude).  Old PK fonts
  came from older Metafont sources (Computer Modern had at least one
  major revision), and dvips may have had rounding quirks.  So no single
  glyph decides: each glyph is evidence, scores tolerate outliers (a
  few glyphs a pixel off, or differently shaped), and confidence is the
  margin between the best candidate and the best rival of a different
  shape.  Exact matches are a bonus, never a requirement.
- **Deterministic, and no silent twin choices** (Andras's experience,
  Claude).  By far the most common error in practice was cmsl chosen
  for cmr; Andras set `PERL_HASH_SEED=0` to stop pkfix-helper choosing
  between them at random.  psfix gives the same answer on every run, and
  never settles a metric-twin tie (cmr/cmsl, cmbx/cmbxsl, ...) by list
  order alone: shape evidence decides, or the font is flagged.

## 4 Dec 2026: scores are log likelihoods (Claude)

Each glyph's escapement and ink-box disagreement costs minus the log of
its measured frequency for the true font (see `notes/matching.md`),
capped.  So scores add up across glyphs, a margin is a log likelihood
ratio, and the "sure" threshold (3 nats, about 20:1) means the same for
a font of 2 characters as for one of 80.  Priors on magnification are in
the same units.

## 4 Dec 2026: fitted scales are candidates, never sure (Claude)

Each TFM is also tried at the scale that best fits the escapements.
Why: when the true font or size is missing from the candidates, another
font can otherwise win with a confident margin (seen in fasc6a).  A
font matched only at such a scale is reported weak.

*Revised 9 Dec 2026:* weak on metrics alone.  After shape comparison,
see "sure means it will look right" below.

## 4 Dec 2026: shape comparison is part of Phase 1 (Claude)

Metafont renderings settle metric twins (cmr/cmsl), which are the most
common error Andras saw, and they raised the share of fonts named with
confidence from 40% to 81% of the corpus with no confident error
against ground truth (`notes/matching.md`).  Rendering uses one generic
mode (ljfour), not the document's mode, and every font is shape-checked,
including the metric-sure ones (psfix checks its own result).  Renders
are cached under `$XDG_CACHE_HOME/psfix` (`PSFIX_CACHE` overrides);
the cache can be deleted at any time.  This moves part of the CLAUDE.md
Phase 2 into Phase 1; Andras asked for the eyeballing to be automated.
Page-by-page checking of the output stays in Phase 2.

## 9 Dec 2026: "sure" means the substitution will look right (Claude, prompted by Andras)

Andras found 426 weak fonts of 2358 too conservative: his `-k` options
mean "tricky" or "no time", not "no font fits".  The weak fonts split
into a few causes (`notes/matching.md`), and in most of them the doubt
was about the *name*, not the *result*.  The aim is a useful document,
so after shape comparison:

- Candidates that draw the characters used almost alike (mean r under
  0.1 between their renderings) are one shape, as pixel-identical ones
  already were.  A tie between them no longer makes the font weak.
  Within such a group a round size beats a fitted scale.
- A fitted scale, or a few escapements off by a pixel, is forgiven when
  the shapes match the original (mean r up to 0.15) and the margin over
  different-looking rivals is the usual 3 nats.
- Rivals within the margin are drawn until none is left undrawn (up to
  24 extra renderings), and the metric ranking keeps 40 candidates, not
  12, so the shape stage can promote one from far down.  When that
  budget is spent, a candidate not yet drawn is costed as the best drawn
  rival (they are drawn in metric order), not as the leader; one that
  cannot be drawn at all still gets the leader's cost (unknown).

## 9 Dec 2026: Type 1 fonts drawn with Ghostscript (Claude)

Fonts with no Metafont source (Euler, here) are drawn from TeX Live's
`.pfb` with Ghostscript under `-dSAFER`.  The font is put inline in a
generated program, so no file-read permission is needed.  Before this,
an undrawable rival got the best drawn candidate's cost and kept 91
fonts weak.  Ghostscript 9.50 or later is required (SAFER's rework),
the latest release recommended (README); Andras asked for the
dependency to be documented.

## 9 Dec 2026: an extended candidate set, from a profile of TeX Live (Claude, prompted by Andras)

Andras asked for fonts outside the default families (chess) to be found
with the kpse tools, and for a compact profile instead of per-glyph
metrics.  `psfix.profile` lists, from TeX Live's `ls-R`, every TFM with
a Metafont source or a plain Type 1 entry in `pdftex.map`: 6052 of
78945 TFMs (the rest are virtual or PostScript-font metrics, which no
old dvips bitmap came from).  Their widths, heights and depths go in one
gzipped file in the cache (1.6 MB; built in about 2 s; rebuilt when
`ls-R` or the map changes).

- **Built locally, not shipped (Andras, 9 Dec 2026).**  psfix belongs
  on CTAN beside pkfix and pkfix-helper, so a local TeX installation can
  be assumed.  A local build always matches the installed fonts, and no
  data derived from fonts is distributed with psfix.  (Discussed:
  fingerprints such as hashes are clearly fine to ship; metrics probably
  are, with precedent in PDF libraries; anything that can draw a glyph
  is not.  Revisit only for the PDF-repair phase, where a shipped index
  of exact-bitmap hashes could identify fonts on a machine without TeX.)
- **The quick identifier** is a code bitmask (the font must have every
  character used) and a scale fixed by the widest glyph, against which
  the other escapements must agree to about a pixel.  On the corpus this
  keeps the true font every time, but the lists are long (median 282)
  for fonts of a few characters, which fit almost anything.
- **A prior of 7 nats** for an extended font (the derivation is in
  `candidates.py`: about 1% of fonts over ~5800 TFMs, against 99% over
  ~250).
- **Searched only when the default fonts leave doubt** (weak or none),
  and then only if the best default costs more than 7 − 3 nats (below
  that no extended font could be a rival).  Searching for sure fonts too
  was tried: near-twins (Polish, Czech, Concrete CM) fitted by chance and
  turned 26 sure fonts weak.  A sure default font already looks right.
- **An extended font that cannot be drawn drops out** (it is a candidate
  only on shape evidence; the Czech cs fonts fail in Metafont here).  A
  default font that cannot be drawn still keeps the doubt.
- **Exploring while the leader's shapes are poor** (mean r > 0.25): an
  undrawn candidate is drawn when its metric cost alone could beat the
  leader, up to 60 drawings.  Otherwise drawing is as before.  Exploring
  always was tried: in documents made in another mode, fitted sizes fit
  the shapes a little better than the true font (shape errors from a
  mode mismatch are correlated across glyphs, and summing them per glyph
  overcounts) and displaced it in 17 fonts.

## 9 Dec 2026: the same output is not an error (Andras)

"If the output looks the same, this isn't wrong."  A font used for a
few characters may be drawn identically by several fonts, and any of
them will do.  The evaluation harness now counts a different name as
**equivalent** when its rendering of the characters used is within the
look-alike threshold (mean r < 0.1) of the true font's (or of Andras's
hint), and as a **stand-in** when the true font is not installed and
psfix's choice draws the original's shapes well (r ≤ 0.15).

## 9 Dec 2026: shapes alone when escapements are unusable (Claude)

Two kinds of fonts have escapements that identify nothing: overlay or
accent fonts, whose escapements are all 0, and fonts whose escapements
fit no installed font (some 1990s msbm bitmaps grow one pixel per
character code; their shapes are exactly msbm).  For these psfix scales
each default font by the tallest glyph's ink height and names the font
by shapes alone (`shape.by_shape`).  The fallback is accepted only if
it is sure or its shapes are not poor (r ≤ 0.25); otherwise the font
stays unnamed.

## 9 Dec 2026: a font dvips named but that is not installed is guessed (Claude)

Before, such a font was left unnamed.  Now psfix guesses an installed
font for it, as for a font without a comment, and records the missing
name (`Naming.missing`): fasc6a's lhwnr8 is drawn by wncyr10 at 0.8X,
arab8 by omsea1.

## 9 Dec 2026: explanations for fonts that stay bitmaps (Claude, asked by Andras)

`psfix/explanations.toml`, shipped with psfix (psfix's own text), holds
notes by TFM name glob (Metafont-only fonts such as bbm and chess; fonts
not in TeX Live and where they came from, researched on CTAN and the
web, with sources and inferences marked) and by situation (zero
escapements, escapements that fit nothing, no Type 1 version, named by
dvips but not installed).  The report prints them grouped by note, and
the starter map puts them as comments above each entry.

## 9 Dec 2026: the document's own fonts as context (Claude, prompted by Andras)

Andras asked whether the work he did by hand on fonts of a few
characters (printing old and new glyphs side by side, then guessing)
could be stored and reused.  Two kinds of store were measured on the
corpus:

- **Exact glyphs seen before** (a store of bitmap fingerprints from
  fonts named elsewhere): leaving each document out, only 17 of the 183
  weak fonts had every glyph identical to a sure font in another
  document, and some of those are dots and bars that many fonts draw
  alike.  Old documents come from too many modes and resolutions.  Not
  built; see `improvements.md`.
- **What a person reads from the rest of the document**, which is what
  most of the hand-made overrides encode: a footnote dagger in a 10pt
  paper is cmsy8, because the paper's other fonts come in 10, 8, 7 and
  5 points.  Built in, as two priors (`candidates.Context`), used in a
  second pass over the fonts that are not sure after the first:
  - a size (design size x magnification) that none of the document's
    sure fonts uses costs 2.5 nats (measured 3.0: of sure fonts of 1-3
    characters, 84% are at a size used elsewhere, of their closest
    rivals 20%);
  - a family that none of them uses costs 2.0 nats (measured 2.8: 81%
    against 21%), rounded down further because the two overlap.

  Neither applies when nothing in the document is sure.  Fonts that are
  sure after the first pass are not revisited: they already look right.

Knuth's fascicle drafts (fasc5a, fasc6a) are counted apart in the
evaluation from now on (Andras): they are working drafts with scripts
nobody has, not the papers and reports psfix is for.

## 9 Dec 2026: fewer fonts in the PDF, among look-alikes only (Andras, Claude)

Andras: all else equal, prefer cmrN already in the document to a new
family or a new cmrM, though this sometimes points the wrong way.
Measured as evidence of which font was used, it is weak: a sure font of
1-3 characters reuses a TFM of the document in 21% of cases, its closest
rival in 15% (about 0.4 nats; script-size math fonts are seldom used
elsewhere).  So it is not a prior.  It is applied where "all else equal"
holds: among look-alikes (candidates that draw the characters used
alike, within the margin), a TFM the document's sure fonts already use
is chosen (`naming.reuse`, `naming.fewer_fonts`).  The output is the
same and the PDF has one font fewer.  Status and margin are unchanged.

Limits, each from a case in the corpus:

- **Same size, within 2%.**  Look-alikes are judged at the document's
  resolution, but the PDF draws the vector font at its size: cmsy7 at
  1.095X for cmsy8 would print 4% smaller (degree `Fw`, where cmsy8 was
  also Andras's choice).  cmmi10 at 0.9X for cmmi9 is the intended case.
- **Not to a fitted scale** (lasy10 at 0.8142X for lasy8).
- **One font at a time, smallest first**, each seeing the renames before
  it: otherwise two fonts can swap TFMs and save nothing
  (purelyFunctional: cmtt9 and cmtt10).

## 9 Dec 2026: psfix fix writes the font definitions itself (Claude)

The 4 Dec plan was pkfix's method: a DVI per font, dvips on it, and its
output spliced in.  Reading dvips's output for Type 1 fonts showed a
simpler way that is also more exact.  A replaced font becomes

    /Fa <widths> {} N SIZE /CMR10 rf

with `rf` from dvips's `texps.pro` (read from the TeX installation at
run time, not shipped) and the font program from TeX Live's `.pfb`, as
pdfTeX's map names it.  psfix writes the definition itself:

- **The widths are the original escapements**, read from the bitmap
  font, so every character advances exactly as before and the layout
  cannot drift, even where a TFM width would round differently.  (dvips
  would write the TFM widths rounded to pixels; for the right font they
  are the same numbers.)
- **The whole font is embedded**; Ghostscript subsets it when it writes
  the PDF.  The rewritten PostScript is bigger than pkfix's, but it is
  only an intermediate: Andras wants the PDF (9 Dec 2026), and
  `--ps` keeps the PostScript when asked.
- No DVI writer, no dvips run, no merging step: fonts that share a
  `.pfb` share one embedded program.

Fonts stay bitmaps when they are not sure (or accepted), have no plain
Type 1 entry in pdftex.map, lack a character used, are scaled by dvips
(`dfs`, 1 font in the corpus), or sit in an embedded figure (4 fonts:
the figure has its own TeXDict, without `rf`).  `fix` refuses to
overwrite an existing PDF without `--force`: beside a `.ps` in
`~/bib/papers` there may be an archived PDF.

Checked on the whole corpus (87 files; `85-663.ps` refused as before):
every file converts, page counts match, and rendered at 100 dpi, the
original and the PDF differ in at most 4% of ink pixels on any page
(mean about 1%, with a one-pixel tolerance), the rest being the
bitmaps' heavier strokes.  The worst pages are dot leaders in 300 dpi
documents (Domains_a4, 6.6%).  One fix came out of this: dvips 5.98
(fasc5a) defines bitmap fonts at a FontMatrix of 1/66.67 and scales each
back with a line after its definition, `/Fa load 0 Fa currentfont
66.67 scalefont put`; that line must be removed with the definition, or
it scales the Type 1 font too.  Ghostscript writes a bitmap font as
several Type 3 objects (a plain conversion of dshandbook02 gives 58 for
its 28 fonts), so `pdffonts` counts overstate the bitmaps left.

## 9 Dec 2026: `fix` puts reversed pages in reading order (Andras asked)

Some files were made with `dvips -r`, which writes the last page first
(for face-up printers); their PDFs read backwards.  Andras: "It seems
easiest to fix this in psfix."  `fix` now reverses them by default
(`--keep-order` to leave them).

- **Signal: `%%Pages: N -1` in the header**, dvips's order field.  In
  the corpus and `~/bib/papers` it marks exactly the 5 files whose page
  labels descend (BKK, ph, struc94, borst-bruno-coffman-phillips,
  coffman-even).  `%%PageOrder: Descend` is not used: dvips 5.60 wrote
  it into sharpstoc, whose pages ascend (`%%Pages: 10 0`); struc94 has
  no `%%PageOrder` at all.  The labels themselves are not used either:
  front matter and restarts make them non-monotonic in ascending files.
- Each page is moved as a block, from its `%%Page:` line to the next
  (or `%%Trailer`); dvips pages are self-contained (`bop` ... `eop`).
  `%%Page:` lines inside embedded figures are skipped.  The ordinals are
  renumbered and the header says `%%Pages: N` and `%%PageOrder:
  Ascend`.  Files split into dvips sections (fonts loaded between pages)
  would be left last first, with a note; none are in the corpus.
- Checked: the 5 PDFs have the title on page 1 and the right page count.

## 16 Dec 2026: what `fix` does with weak fonts (Andras; details Claude)

Andras: "try to avoid adding unusual fonts not already in the include
set when a common font would do nearly as well (in particular for
few-glyph cases), and also try to avoid bitmaps unless we really could
only replace them with an unusual font."  The default (`naming.choose`):

- **Common** = in the set psfix searches by default (the default
  directories plus the mapping's `include`), or of a family another sure
  font of the document uses.  **Unusual** = only in the extended set.
  Rare default families (lcircle, euex, cmtex) count as common: they are
  in the include set, and the family prior already prefers cm* among
  equals.
- A weak font is replaced by the best of the drawn candidates within the
  sure margin whose shapes fit (r <= `POOR_SHAPE`, 0.25) and that are
  common (with a Type 1 version, if any has one).
- It stays a bitmap when no candidate within the margin draws its
  characters (r > 0.25: a replacement would print other characters;
  the sure fonts of the same documents fit at a median r of 0.04-0.09,
  90% under 0.17), or when only unusual fonts do.
- A sure font with an unusual name is renamed to a common look-alike at
  the same size, if one exists (none in the corpus).
- `--accept-weak` (every weak font by its best guess) and `--sure-only`
  (none) remain.

The kind of doubt (`shape.doubt`) is reported, not used to decide:
"variant" when the rival's rendering is no further from the best's than
the best is from the original (and the best fits), "identity" otherwise,
with glyph names from the Type 1 encodings where they differ.  `fix`
counts variants and lists identity guesses as worth a look; its exit
status is 1 when there is one, or a font kept for doubt.

Corpus without Knuth's drafts (eval38): of 107 weak fonts, 79 are
replaced (32 variants, 41 identity, 6 unclassified) and 28 kept (no
shapes fit).  Of the replaced ones with a hint: 5 agree, 8 were `-k`
(gains), 6 disagree; rendering favours psfix's choice in 5 of those 6
(BKK `Fp` cmsy6 r 0.04 against the hint's cmsy7 r 0.21; conn `Fb`
cmsl10 0.11 against cmti10 0.23; ...) and thesis `Fm` is a tie (cmmi10
0.152, cmti10 0.158), listed as worth a look.

## 17 Dec 2026: `reference/` removed (Andras)

With the repository public on GitHub, Andras asked whether `reference/`
was still needed.  It was not: no code or test used it.  Removed:

- `pkfixh`, `pkfixhprob`, `pkf`: replaced by psfix.  The baseline
  (`notes/baseline.md`) records what they did, and the corpus's
  `.pkfixh` files keep the commands themselves.
- `pkfix-helper.diff`: its ideas are in CLAUDE.md and in psfix.  Most of
  its lines were pkfix-helper's own (LPPL) code, as diff context.
- `pkfix-helper-example.txt`: restated in `notes/failure-modes.md`,
  without its local paths or the paper it names, with psfix's status on
  each item.  Of the 30 corpus disagreements rendered for it, psfix's
  choice draws the original closer than the hint in 27, and equally
  well in 3.

The files stay in the git history.

## 17 Dec 2026: `psfix census` (Andras asked; details Claude)

Andras asked for a script to survey an archive of PostScript files, as
data on which files to look at next.  It is a subcommand, not a script,
since it will recur.  Choices:

- **Naming by default**, `--quick` to only read the files.  Only naming
  tells "fix" from "look"; dvips's comments alone say just which files
  need guessing.  The corpus (90 distinct dvips files) takes 5 minutes
  with a warm cache: 3.3 s per file, 21 s for the largest (fasc5a,
  fasc6a).
- **TSV, one row per file, written as each is done**, so that
  `--resume` can continue an interrupted run.  It reads back the paths
  already listed.  `--fonts` adds one row per font, for questions across
  the archive (which fonts are most often weak, ...).
- **Copies are skipped** by the SHA-1 of the decompressed PostScript
  (the corpus has six: `X.ps` beside `X.ps.gz`, and 1996-02 =
  UU-CS-1996-02).
- An error while naming a file is a row, not the end of the census.
- `next` is `look` exactly when `fix` would exit with 1 (identity
  guesses, and fonts kept for doubt).  Fonts kept for other reasons (in
  a figure, no Type 1 version) don't make a file `look`: nothing a human
  decides would change them.

Not done: `.Z` (compress) files and PostScript inside `.tar.gz` or
`.zip` (~/bib/papers has 47 `.tar.gz`, but no `.Z`), and PDFs that
already contain dvips bitmap fonts (the later "repair PDFs" phase).

## 17 Dec 2026: preparing for PyPI (Andras asked; details Claude)

- The name `psfix` was free on PyPI and TestPyPI (checked 17 Dec 2026).
- The first release is 0.1.0, "Development Status :: 3 - Alpha": it works
  on Andras's collection, but the command line may still change.
- The author is listed by name only, with no email address (Andras can
  add one).  Project URLs point to github.com/ott2/psfix.
- ~~Uploads go through a GitHub release and PyPI trusted publishing.~~
  Replaced the same day (below).
- A `tests` workflow runs the offline tests on Linux and macOS, Python
  3.11-3.14, without TeX Live or Ghostscript (4 tests skip).  Only 3.14
  and 3.15 were tried locally.  A scan found no features newer than 3.11.
- The sdist carries the tests (`MANIFEST.in`); `tools/check_dist.sh`
  checks a build before a release.
- The README is the PyPI page.  It gained install instructions, what
  psfix needs, and the mapping-file format, and its links to `notes/`
  are now absolute.

## 17 Dec 2026: release like the sibling projects (Andras)

Andras: reuse the GitHub workflow of the sibling projects
(`../isabelle-block`), so that `gh` isn't needed.  Pushing a `vX.Y.Z`
tag makes the GitHub Release, with the version-bump commit's message as
its notes (`.github/workflows/release.yml`, a copy of isabelle-block's
that differs only in the Release title).  Andras uploads to PyPI by hand
with `twine upload -r pypi-psfix`.  The trusted-publishing workflow is
gone.  Between releases the version ends in `.dev0` (now 0.1.0.dev0).
The process is in `notes/releasing.md`.  The `tests` workflow stays: it
needs no `gh` and no secrets.
