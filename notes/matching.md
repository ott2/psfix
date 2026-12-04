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
