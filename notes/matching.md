# Matching experiments

## 4 Dec 2026: integer escapements and ink boxes (Claude)

Data: the 37 fonts in Report-609-1998 and Report-611-1998, whose
`DVIPSBitmapFont` comments give the true TFM and size.  Escapements and
ink boxes were read from the file with `psfix.dvips`, and TFM metrics
with `psfix.tfm`.  Scripts: `scratch/test_dx.py`, `scratch/proto_match.py`
(untracked).

**Escapements are integers predicted by the TFM.**  For the true font,
`dx == floor(width_pt × dpi / 72.27 + 0.5)` held for 306 of 314 glyphs.
The 8 exceptions were each 1 pixel too wide, and not near a rounding
boundary (28.60 → 30, 25.25 → 26).  They are specific characters: cmsy †
and ‡ (codes 121, 122) at 6pt and 8pt, cmr8 `m`, cmr10 `i` at 10.95pt.
*Inference:* the PK fonts at that site were not made from exactly the
TFMs in TeX Live 2026.  So scoring must tolerate a few characters a pixel
or two out, and must not reject a font for one bad character.  This
matters, because † and ‡ are the footnote symbols the baseline misread.

**Ink boxes add a lot.**  Candidates: 245 TFMs from TeX Live's cm,
amsfonts, latex-fonts, bbm, stmaryrd, rsfs and knuth-lib directories, at
magsteps 1, 1.095, 1.2, 1.44, 1.728, 2.074, 2.488.  Two scores, averaged
per character:

- (a) escapement only: `min(|dx − predicted|, 3)`;
- (b) (a) plus half the difference, capped, between the bitmap's top and
  bottom (`voff`, `voff − height`) and the TFM height and depth in pixels.

| | true font ranked first |
|---|---|
| pkfix-helper 1.6 (sum of squared width errors) | 26 / 37 |
| (b) escapement + ink box | 32 / 37 |

(b) runs in about 0.3 s for both files, with no Ghostscript.  It got all
the single-symbol fonts that pkfix-helper missed in these files, except
those listed next.  The weights in (b) were a first guess, not tuned.

The 5 still wrong under (b):

- Report-609 `Fc` (cmr10, 9 chars) and Report-611 `Fy` (cmr9, 5 chars):
  cmss ranked above cmr.  Widths agree for those characters; the box
  term favoured the sans.
- Report-609 `Fb` (cmsy10, 1 char): true font 9th.
- Report-611 `Fj` (msam10): msam9@1.095X first, msam10 second.  These
  are nearly the same size; a prior towards 1.0X would settle it.
- Report-611 `Fx` (eusm9, 1 char): true font 4th.

Pairs that metrics can never separate (cmr/cmsl, cmbx/cmbxsl, cmmi/icmmi)
tie under both scores, as expected.  They need the glyph shapes.

## Consequences for the design

- Report confidence as the margin to the best candidate *of a different
  shape*, with the number of characters, not as the raw score.
- Treat ties between metric twins (cmr/cmsl, ...) as unresolved unless
  the shapes are compared.  In Phase 1, show them on the contact sheet.
- Prefer magnification 1.0 and the standard magsteps, in that order, when
  scores are equal.
- Generate the candidate list from TeX's font directories, not from a
  fixed list.

## 4 Dec 2026: a close call settled by rendering (Claude, for Andras)

1996-02 (= UU-CS-1996-02) font `Fb` is a single *k* at 14.4pt.  Andras
had overridden pkfix-helper's cmmi12 @1.2X with cmmi10 @1.44X, and was
unsure.  Scripts: `scratch/close_call.py`, `scratch/mf/` (untracked).

- Metrics: escapement 61 px.  cmmi12 @1.2X predicts 60.88 (→ 61);
  cmmi10 @1.44X predicts 62.24 (→ 62).  Heights agree.
- Shapes: both rendered by Metafont at 600 dpi in all 18 of the 600 dpi
  modes in `modes.mf`, and compared with the original bitmap pixel by
  pixel (ink boxes aligned, shifts of up to 2 px tried).  Best
  results: cmmi12 @1.2X differs in 15 of about 1020 pixels (modes
  `ricohsp` and `ljfzzzfr`, which give the same bitmap); cmmi10 @1.44X in
  205 at best.  The ink box of cmmi12 @1.2X is the original's, 52 × 84;
  cmmi10's is 53 wide.
- Check of the mode on a font not in doubt (`Fr`, cmr10, 10 glyphs, mode
  `ricohsp`): comma, T, g and o identical, s, y within 1–6 pixels, A and w
  within 19, but a 81 and m 158 (and 1 px wider).  *Inference:* the
  site's PK fonts came from a slightly different version of the CM
  sources, which also explains the rare one-pixel escapement errors.

Conclusions:

- cmmi12 @1.2X is the answer for `Fb`, with good evidence.
- **The bitmap-hash hypothesis is half right.**  With the right mode,
  many glyphs are pixel-identical, but not all, so matching must count
  differing pixels rather than compare hashes.
- Rendering candidates with Metafont is cheap (a second or so per font)
  and settles close calls that metrics can't.  The document's mode can be
  found once per document from its large, unambiguous fonts, then reused
  for the hard ones.  This is the Phase 2 matcher; it also answers
  cmr/cmsl twins without a slant heuristic.

Andras's comment (4 Dec 2026): his overrides are hints, not ground
truth; where he couldn't identify a font he kept the bitmap (`-k`).
Evaluation against `corpus/zip/` therefore reports agreements,
disagreements (each settled by rendering evidence), and fonts Andras
kept that psfix can name.
