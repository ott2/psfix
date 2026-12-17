# Ideas for later

- **CTAN and TeX Live packaging** (Andras: psfix belongs beside pkfix
  and pkfix-helper).  A TeX installation can be assumed, but not Python:
  TeX Live on Windows does not bundle it, so the README should say
  so, and the scripts should keep to the standard library.  TeX Live
  installs scripts under `texmf-dist/scripts/<pkg>/` with a link in
  `bin/`; psfix's entry point should run from there without
  `pip install`.  CTAN wants a README, a licence statement (MIT is
  accepted) and, ideally, a man page or PDF manual.

- **Exactness per document.**  In a document made in ljfour, the true
  font reproduces almost every glyph exactly, so an exact match should
  weigh more there than the fixed 1.5-nat step; in other modes, less.
  Estimating the exact-match rate from the document's sure fonts (two
  passes) would sharpen one-character fonts.
- **Rendering order.**  Unsettled fonts can take 20+ renderings to rule
  out candidates that lead on metrics; comparing a cheap feature (ink
  count, aspect) first would skip most of them.
- **The document's own mode.**  Rendering in ljfour reproduces the 1998
  files exactly; older files are a few pixels off.  Finding the mode
  once per document (from fonts already sure) would make the shape
  evidence sharper, e.g. for 1996-02 `Fb`.
- **A store of confirmed bitmaps.**  Record the glyph fingerprints
  (resolution, code, escapement, a hash of the bitmap) of every font a
  user confirms in a mapping file, and name the same bitmaps the same
  way in later documents.  Measured on the corpus across documents, it
  would settle only about 13 of 110 weak fonts, but within one report
  series (one site, one printer mode) recurrence should be higher;
  untested.  Hashes only, so a store from Andras's corpus could be
  shipped (his call: it derives from private files).
- **Context beyond sizes and families.**  The context priors
  (decisions.md) leave cmsy against cmbsy at the same size undecided.
  Whether the document uses bold math elsewhere (cmmib, cmbsy at other
  sizes) is the natural next piece of evidence.
- **Vector glyphs for fonts with no Type 1.**  52 of the 245 default
  candidates (bbm, the icm fonts) and chess have Metafont sources but
  no Type 1 in TeX Live, so naming them does not remove the bitmap.
  Metafont at a high resolution plus `potrace` (installed) would give
  outlines, which psfix could write into the PostScript as a Type 3 font
  with vector glyph procedures; mftrace did this for whole fonts.  The
  same tracing of the document's own bitmaps is a last resort for fonts
  nobody can name (fasc6a's tamil8, arab8, heb8: not in TeX Live).
- **Shortlist tighter.**  The extended set's shortlist is long for
  fonts of a few characters (median 282); adding the ink box (height and
  depth against the TFM) to the quick test would cut it.
- **Ties between identical renderings** are broken alphabetically
  (chess10 at 0.542X and chess20 at 0.2695X draw the same pixels).  The
  name in the font's own TFM checksum or the document's other fonts
  could break them better.
- **Speed.**  Matching is about 0.1 s per font with a warm cache; a cold
  cache renders about 3000 GF files for the whole corpus (6 min).
  Rendering only the characters used (a small driver file for mf) would
  cut that.
- **1.1X versus 1.095X.**  Some sites made fonts at 1.1 (660 dpi at 600),
  which fits 1996-02 better than \magstephalf; check whether a series
  prior for 1.1 settles fonts like 1996-02 `Fp` (75/86 escapements).
- **Tests for the failure modes nobody has a document for.**  The
  "unchecked" entries in `notes/failure-modes.md` (1 read as ∞, ≤ as ⊊,
  bbm at 1.1X, ...) could each become a small TeX file run through dvips
  with the `DVIPSBitmapFont` comments removed, so that the fixture can be
  shared.  These would need TeX Live, so they would run as an optional
  suite.
- **Census: more sources.**  Read PostScript inside `.tar.gz` and
  `.zip` members (as data, without extracting), and `.Z` files.  Count
  PDFs that hold dvips Type 3 bitmap fonts (`pdffonts`), as input for
  the PDF repair phase.
- **Census in parallel.**  `render.run_mf` writes into the shared cache
  directory, so two processes drawing the same font would collide.
  Drawing in a private directory and renaming the GF file into place
  would make `--jobs N` safe.
