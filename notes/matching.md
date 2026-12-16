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

## 4 Dec 2026: the Phase 1 metric matcher, evaluated (Claude)

`psfix/match.py`, evaluated with `tools/evaluate.py` on all 86 dvips
files (2358 fonts, about 20 s).

**Ink overshoots the TFM box, one-sidedly.**  Over 2467 glyphs of fonts
named by comments (Report-609, Report-611, fasc6a), ink top minus TFM
height, rounded to pixels: 0 in 48%, +1 in 33%, +2 in 10%, +3 in 2%,
−1 in 2%; the bottom against the depth is the same.  The prototype's
symmetric penalty was therefore biased toward fonts a little too large
(fasc6a `Fw`, cmtt8, lost to cmtt9 @0.9X).  Costs are now minus log
likelihoods from these frequencies, and the escapement costs from the
306/314 measurement, so a margin is a log likelihood ratio.

**A missing candidate made the matcher falsely sure.**  fasc6a uses odd
sizes (cmssq8 at 8.22pt, cmtt12 at 7pt) and fonts outside the default
set (chess20).  With the truth absent, another font fitted and won by a
wide margin.  Fixes: each TFM is also tried at its own fitted scale
(prior 4 nats), which competes and lowers the margin; a best match at
a fitted scale is never "sure"; nor is one whose escapements miss on
more than 1 + 10% of the characters.

Against the comments (168 fonts in Report-609, Report-611 and fasc6a):

| | sure | weak | none |
|---|---|---|---|
| right | 73 | 63 | |
| truth among the near-ties | | 14 | |
| wrong | 0 | 7 | 11 |

The 11 "none" and most of the 7 wrong are fasc6a's non-Latin scripts and
chess, outside the default candidates (to be named with `include`).
Of 2358 fonts, 935 are sure, 1390 weak, 33 none.  Most weak ones are
metric twins (cmr/cmsl, cmsy/icmsy) at margin 0: shape comparison is
needed to settle them, as expected.

## 4 Dec 2026: shapes in Phase 1 (Claude)

`psfix/gf.py` reads Metafont's GF output (checked against `gftype
-images` on 36 GF files: identical except glyphs over ~80 px wide, which
gftype wraps).  `psfix/render.py` runs `mf` in mode `ljfour`, magnified
to the PK resolution; `psfix/shape.py` compares each glyph with the
original and re-ranks.

**Shape ratio r** = differing pixels / ink in both, per glyph (scripts
`scratch/shape_stats.py`, `scratch/sidebyside.py`):

- Report-609/611 (dvips 5.86): for the true font, r = 0 for all 312
  glyphs.  *Inference:* those PK fonts were made in ljfour, the default
  600 dpi mode of later TeX distributions.
- Older files (1996-02, TUB-350 at 300 dpi, RUU-CS-1992-12, diss),
  metric-sure fonts: r < 0.05 for 69% of glyphs, 0.05–0.15 for 25%,
  rarely over 0.25.
- Rivals: cmsl against cmr about 0.3–0.4 per glyph; the `icm*` fonts
  1.0 (they draw nothing); sizes a step apart 0.05–0.2.

Euler (eu*) has no Metafont source in this TeX Live; those fonts get no
shape evidence and are reported weak if they come out best.

**Whole corpus with shapes** (2358 fonts, 57 s with a warm cache of 53 MB,
2932 GF files; about 6 min cold):

| | before shapes | with shapes |
|---|---|---|
| sure | 935 | 1900 |
| weak | 1390 | 426 |
| none | 33 | 32 |
| truth: right and sure | 73 | 137 |
| truth: wrong and sure | 0 | 0 |

Against Andras's hints: 122 agree (sure), 39 agree (weak), 37 fonts he
kept as bitmaps are named with confidence, and 29 sure disagreements.
In all 29, psfix's choice is closer to the original than the hint, and
in 18 it is pixel-identical (e.g. praaa56pp `FB` cmr10 @1X, not @1.2X;
number-sparse `Fa` cmsl8, not cmsl10 @0.8X).  Three Euler fonts that
were sure on metrics alone are now weak (not checkable).  1996-02 `Fb`
is close in ljfour (r 0.106 against 0.117), consistent with the
exact-mode result above.

Lessons, now rules in the code:

- cmtex and cmtt draw ASCII identically; renderings identical on the
  characters used count as one shape, and a small family prior names the
  common font (cmtt).
- Least-squares scales are slightly off (cmtt8 "at 7pt" fitted 0.879);
  fitted scales also try the nearest whole or half point.
- pkfix-helper's scales include the DVI magnification
  (`\magnification`), psfix's don't; compare accordingly.

## 9 Dec 2026: why so many weak, and what changed (Claude, for Andras)

Andras: 426 weak of 2358 seemed too many.  Tallied by the rule that made
each weak (eval9; the 373 printed, i.e. all but the 53 weak fonts that
agreed with a hint or the truth):

| cause | fonts |
|---|---|
| rival of the same family within 3 nats, drawn | 114 |
| rival of another family, drawn | 76 |
| rival not drawn (Euler: no Metafont source; or past the render limit) | 91 |
| fits only at a fitted (odd) size | 60 |
| more than 1 + 10% of escapements off | 22 |
| shapes poor, or best not drawable | 10 |

Measured on those fonts: 67 had a best candidate reproducing the
original pixel for pixel; 79 of the odd-size and escapement cases had
shapes matching to mean r < 0.15; 53 rivals drew the characters used
within mean r 0.05 of the best.  The doubt was mostly about the name,
not about what the PDF would look like.  Changes (decisions.md, 9 Dec):

- Euler drawn from Type 1 with Ghostscript, via pdftex.map (eurm6 and
  eurm8 use eurm7.pfb there, as in a pdfTeX PDF).
- Look-alike rivals (mean r < 0.1 between renderings) are one shape;
  within them a round size beats a fitted one (Report-611 `FE`).
- Odd sizes and missed escapements forgiven when shapes match (r ≤ 0.15).
- More candidates reach the shape stage (40 kept, 24 extra drawings);
  once the budget is spent, an undrawn candidate counts as no better
  than the best drawn rival.  thesis.ps `Fy` was cmbx12 at a fitted
  2.1056X only because cmbx10 @2.488X (Andras's choice, closer) was 13th
  on metrics and never drawn.

| | eval9 | eval14 |
|---|---|---|
| sure | 1900 | 2132 |
| weak | 426 | 194 |
| truth: right and sure | 137 | 152 |
| truth: wrong and sure | 0 | 0 |
| hints: agree (sure) | 122 | 156 |
| hints: kept, now named with confidence | 37 | 62 |
| hints: sure disagreements | 29 | 46 |

Of the 46 sure disagreements, psfix's choice renders closer to the
original in 43, equally close in 2, and further in 1: diss.ps `FT`,
eufm9 @1.3X (r 0.096) against the hint eufm10 @1.2X (r 0.056).  eufm9 has
no Type 1 of its own (pdftex.map draws it from eufm10.pfb), so its
"rendering" is eufm10 scaled, and shape evidence between Euler sizes is
weak.  Not fixed.

The 194 left: mostly one- to three-character fonts with a
different-looking rival within 3 nats, in documents not made in ljfour
(no exact matches, so r of 0.15 against 0.25 is only about 1 nat per
glyph); 23 odd sizes whose shapes don't match well; the chess fonts.
Wall time 70 s for the corpus with a warm cache.

## 9 Dec 2026: the extended set (Claude, for Andras)

`psfix.profile` adds 6052 TFMs (those with a Metafont source or a plain
Type 1 in pdftex.map), searched only for fonts the default set leaves
weak or unnamed.  eval14 (default set) against eval20:

| | eval14 | eval20 |
|---|---|---|
| sure | 2132 | 2145 |
| weak | 194 | 185 |
| none | 32 | 28 |
| truth: right and sure | 152 | 153 |
| truth: wrong and sure | 0 | 4 |
| hints: sure disagreements (psfix closer / equal / hint closer) | 46 (43/2/1) | 46 (43/2/1) |

Status moves: 10 weak → sure, 4 none → sure, 1 sure → weak (kcccdh `Fa`,
one character).  Warm cache: 102 s for the corpus.

The four "wrong and sure" are all in fasc6a and all would look right:

- `Fl`, `Fm`: chess10 at 0.542X and 0.6X; the truth is chess20 at half
  that scale, and the renderings are pixel-identical (chess10.mf draws at
  twice the resolution what chess20.mf draws).  Ties are alphabetical.
- `Fe`: dvng10 at 0.8X for dvng8; they look the same (r 0.039 against
  0.088 for dvng8 itself, a mode effect).
- `Fh`: omsea1 (Omega Arabic) for arab8, which is not in TeX Live 2026;
  r 0.025.  Inference: Omega's Arabic was derived from ArabTeX's.

The truth sizes of chess20 in the dvips comments (34.56pt) are in TeX
points of a 128pt design size: 0.2695X, which reproduces the original
exactly (r 0.000).

Not found, because TeX Live 2026 has neither Metafont nor Type 1 for
them: tamil8, omthai, tel10b, tifi10, lhwnr8, heb8, bengali8, ygr8.

Two failed attempts, kept as decisions (decisions.md): searching the
extended set for sure fonts too, and exploring always.  Both lost sure
fonts in documents made in another mode, where fitted sizes and
near-twins fit the shapes a little better than the true font.  That is
the strongest argument yet for finding each document's own mode
(improvements.md).

## 9 Dec 2026: where the remaining doubt is (Claude, for Andras)

Andras asked whether the weak fonts concentrate in a few font names.
They do not (eval20, 185 weak): 145 are fonts of 1 to 3 characters, and
their best candidates are the commonest fonts, cmsy (46), cmr (37) and
cmmi (31).  The rivals are the same family at a neighbouring size
(cmsy10 against cmsy9 at 1.095X) or the bold variant (cmsy against
cmbsy).  This is ambiguity in tiny fonts, not unknown fonts; the web
cannot help, the document's own mode and a context prior might
(improvements.md).

The unnamed fonts (28) were more interesting:

- Five blackboard-bold fonts in algcomp, diss and handbook have
  escapements that grow by exactly one pixel per character code
  (handbook `Fp`: C 39, F 42, G 43, M 49, N 50, R 54, Z 62), which no TFM
  can match; dvips's own trailers were checked (algcomp `FB`, C:
  `1A1E7E9C15`, escapement 0x15 = 21 px for a glyph 26 px wide).  By
  shape alone they are msbm, exactly or nearly (handbook `Fj` msbm7 r
  0.000, algcomp `FB` msbm10 r 0.007).  Cause not found: the AMS
  distributed PK files until AMSFonts 3.0, and 3.03 fixed
  "inconsistencies with the character widths in the corresponding TFM
  files" (https://www.ctan.org/tex-archive/fonts/amsfonts); neither
  explains this pattern.
- Fonts whose escapements are all 0 (overlays): Domains_a4 `Fj`, 26
  glyphs, is line10 (LaTeX's picture lines) by shape, margin 35.8.
- fasc6a's fonts not in TeX Live (research by a subagent, sources in
  `psfix/explanations.toml`): only tel10b is on CTAN (TeluguTeX,
  Metafont, not in TeX Live); wntamil's licence prevents distribution;
  the rest were not found anywhere under these names.  Omega's Tifinagh
  lacks fasc6a's codes, and its Hebrew draws differently (r 0.72).

After the shape-only fallback, eval23 against eval20: none 28 → 13 (11
to sure, 4 to weak; no other status changed).  Ground truth: 153 right,
3 equivalent, 2 stand-ins (lhwnr8 as wncyr10, arab8 as omsea1), 2 right
but weak, 8 unnamed (the fonts nobody has), and none wrong.

## 9 Dec 2026: context priors (Claude, for Andras)

Corpus without Knuth's drafts (2240 fonts; eval23 to eval25):

| | before | sizes | sizes and families |
|---|---|---|---|
| sure | 2051 | 2109 | 2130 |
| weak | 183 | 131 | 110 |

Ground truth (Report-609, Report-611) is unchanged: 101 right and sure,
1 right but weak, none wrong.  Against Andras's hints: agree and sure
158 to 165, kept fonts now named 68 to 76, and 9 new sure disagreements.
All 9 were rendered: in 8, psfix's choice draws the original better than
the hint (for example average `Fl`: cmsy6, r 0.04, against cmsy9, r
0.17; conn `Fa`: cmmi10, r 0.17, against cmti8, r 0.26).  thesis `Fc`
(capital F and S) is a tie: cmcsc10 at 10.95pt r 0.125, cmr8 at 11.2pt
r 0.122; the document's 10.95pt size decided it.

Six fonts changed name as well as status, all to more plausible names
(bt-acc-cc `Fu` cmmi10 at 1.1X instead of a fitted cmmi12 at 0.9367X;
counting `Fi` cmex10 instead of md-chb7v; Domains_a4 `Fa` msam10 at 1X
instead of msam8 at 1.2X).

Seven fonts (cmr6 at 1X against cmr5 at 1.095X, 2-3 characters) are
weak at margin 2.9: evidence 0.4 plus the size prior 2.5.  They looked
sure with the size prior alone only because cmr5 at 1.095X had fallen
out of the 40 candidates kept for the shape stage; the prior was not
tuned to push them over.

What is left (110 weak): 32 are a choice between two families the
document both uses (cmsy against cmbsy, cmr against cmbx) at the same
size, where context cannot help; the rest are spread thinly.  Only 13
have glyphs identical to a sure font in another document.

## 9 Dec 2026: fewer fonts (Claude, for Andras)

With look-alikes renamed to a TFM the document already uses (eval28),
12 fonts change name, none changes status, and ground truth is
unchanged.  Against Andras's hints, one agreement becomes a
disagreement: purelyFunctional `Fm`, cmmi10 at 0.9X for his cmmi9 (both
9pt; this is the rule working as intended).  Before the limits in
decisions.md, 40 fonts were renamed and 6 agreements were lost, mostly
to look-alikes at another size.

## 16 Dec 2026: kinds of doubt, and the box of a drawn candidate (Claude, for Andras)

Andras asked whether "123" against "*^+" (a doubt about which
characters these are) can be told from two slightly different "123"s (a
doubt about size or variant).  For the 112 weak fonts outside Knuth's
drafts (eval28), the best and its rival were rendered and compared with
the original (fit) and with each other (between), with ad hoc cut-offs
(`scratch/rival_kind.py`, `rival_classes.py`):

| kind | fonts |
|---|---|
| variant: between <= the best's fit (the original cannot tell them apart) | 59 |
| decided by shape: the best fits (r <= 0.15), the rival is far off | 17 |
| conflict: the rival's shapes fit better, metrics or priors win | 15 |
| doubt: the best fits poorly and the rival differs | 21 |

The TFM coding scheme is a poor identity signal (cmr6 and cmr5 differ
in it: "TEX TEXT" against "TEX TEXT WITHOUT F-LIGATURES").

**Why "decided by shape" fonts were weak: the TFM box.**  survey `Fb`
(a centred dot): cmsy10 at 1.2X draws it with r 0.003, its rival
cmmi8 at 1.44X with r 0.60, yet the margin was 0.0: cmsy10 paid the box
cap on both edges (7.8 nats), as the dot's TFM box (up to the axis and
beyond) is far from its ink.  The same for lcircle10 (coffman-even
`Fj`), lasy10, cmex10.

How well a rendering of the true font predicts the original's ink
(`scratch/ink_box_deltas.py`, `ink_box_deltas2.py`):

- fonts named by dvips comments (4038 glyphs, mostly ljfour): top and
  bottom equal for 99.5%, left bearing 98.4%;
- fonts named sure by 6 nats in documents of other modes (48760
  glyphs): 85% equal, 14% one pixel thinner in the original, 1.5% two.

(dvips's `hoff`, read as `128 - x`, is tex.pro's `Cx`: the x of the
bitmap's left edge, the negative of GF's `hoff`.)

Steps, with the corpus outside the drafts (2240 fonts; eval28 had sure
2130, weak 110, truth 101 right sure and 1 right weak):

1. Box against the rendering for drawn candidates, at 1 nat a pixel,
   undrawn ones floored at the leader's box: sure 2062.  The floor made
   hundreds of one-glyph candidates tie ("margin 0.0, shape unknown").
2. The floor only for twins of the leader (same TFM box evidence):
   sure 2138, but 19 fonts sure before became weak, cmr7 losing to
   cmbx10 at 0.7X: one-pixel differences are systematic in a document
   made in another mode.  At 0.3 nats a pixel: sure 2130, but the
   asymmetry that told cmr6 from cmr5 at 1.095X was lost.
3. Per edge: the TFM's evidence where the rendering shows the TFM box
   tight, the rendering's ink elsewhere.  "Tight" as the whole overshoot
   range (-1 to +3) charged fasc6a's Devanagari 3.2 nats a glyph with an
   exact rendering (head line 3 px above the TFM height), and named it
   bold: sure and WRONG.  Tight as 0 or +1 only (81% of glyphs): sure
   2136, weak 104, truth 102 right sure, drafts as before (eval33).
4. thesis `Fy` then went from cmbx10 at 2.488X (the hint) to cmbx12 at
   a fitted 2.1056X: the undrawn round size was judged by its TFM box
   against the fitted one's rendering, and not drawn.  Drawing undrawn
   candidates that could come within the margin with the leader's box
   fixes it (eval34): sure 2133, weak 107, truth 102 right sure, hints
   agree 166 (164), DISAGREE 52 (52), drafts unchanged.  The corpus run
   takes 189 s instead of 133 s once the renderings are cached.

Now sure: survey `Fb`, reach_local_order_sct `Fd` (both as hinted),
C107 `Fb` (cmsy8: the rival that fitted r 0.18 against 0.66),
O-1994-5 `Fp`, praaa56pp `FH`, Report-611 `Fx`, J60 `Fc`.  Newly weak:
four, each a close call between sizes or between cmr and cmss with
middling fits everywhere (J60 `Fv`, natural `FD`, GrMcC-apal96 `FE`,
J60 `Fo`).

