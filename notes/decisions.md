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
