# Failure modes of width matching, and where psfix stands

Andras kept a list of the overrides pkfix-helper needed in practice (it
was `reference/pkfix-helper-example.txt` until 17 Dec 2026; removed with
the rest of `reference/`, see `notes/decisions.md`).  Each entry is a
mistake made by matching widths alone.  Below, each one is restated, with
psfix's status.

The evidence is the corpus evaluation of 16 Dec 2026 (eval38, Knuth's
drafts aside), and renderings made on 17 Dec 2026 of each
disagreement, with psfix's choice and the hint.  r is the mean ink difference of a candidate's rendering
from the original glyphs (0 = identical).  "Hint" means Andras's `-f` in
the corpus's `.pkfixh` files.  Most entries in the list came from
documents that are not in the corpus.  For those, the status says which
mechanism should handle the case, and it has not been checked on the
document itself.

## Keep a font as a bitmap (`-k Fa`)

- Mapping: `Fa = "keep"` (tests/test_mapping.py, tests/test_naming.py).
- By default, `fix` keeps a weak font when no candidate draws its
  characters (r > 0.25), or only unusual fonts do (`naming.choose`;
  tests/test_choose.py).
- Of the 93 fonts Andras kept in the corpus, psfix names 78 sure; 15 are
  weak.

## Families pkfix-helper missed

| Entry | Status |
|---|---|
| bbm blackboard bold at 1.1X | bbm is in the default directories.  The corpus has no bbm font: unchecked. |
| AMS blackboard bold (msbm10 at 1.44X, 1X) | msbm in the corpus: 2 agree, 3 gains, 1 right (truth), 2 size disagreements: counting_suc_ls_sscj `Fa` msbm8 r 0.075 against msbm7 r 0.322; handbook `Fp` a tie (r 0.031 both; its escapements fit no TFM, see matching.md). |
| Cyrillic wncyi10, wncyr10 | Not in the default set, but found through the extended set.  Corpus: wncyr10 2 agree, 1 right, 1 gain; wncyi10 1 right, 1 gain. |
| Thin large roman (cmr17) | In the default set.  The baseline's two failures (UU-CS-1997-31 `Fv`, RUU-CS-1992-12 `Ft`, pkfix-helper's cmbx12 at 1.44X) are now cmr17 at 1.2X, sure; 8 more agree, 1 right. |
| Slanted (cmsl12) | Shape comparison separates cmr from cmsl.  The baseline's width ties (TUB-Math-350-1993 `Fi`, TUB-Math-550-1997 `Fh`) are now cmsl10, sure.  cmsl hints: 3 sure disagreements, all rendering closer for psfix (diss `FJ` cmsl10 at 1.728X r 0.000 against cmsl12 r 0.063; number-sparse `Fa` cmsl8 r 0.000 against cmsl10 at 0.8X r 0.109; 1998_MO_R_2 `Fa` below).  Where a hint says italic, psfix's slanted renders closer: conn `Fh` cmsl12 r 0.060 against cmti12 r 0.256; kstw `Fd` cmsl10 at 1.095X r 0.000 against cmti10 r 0.184; conn `Fb` (weak) cmsl10 r 0.108 against cmti10 r 0.229. |
| Small caps (cmcsc10) | 8 agree, 1 right.  The same failure is in two of the hints: J60 `Fu` is cmcsc10 at 0.75X r 0.079 (hint cmr7 r 0.174), J60 `Fz` cmcsc10 at 0.7X r 0.050 (hint cmr6 r 0.236).  Size disagreements: kstw `Fe` cmcsc10 at 0.8X r 0.000 against cmcsc8 r 0.082; constructing `Fa` (one character, weak) cmcsc10 at 0.9X r 0.187 against cmcsc8 r 0.288.  thesis `Fc` (capital F and S) is a tie with cmr8 (matching.md). |
| `^2` drawn as a box: lasy10 | latex-fonts are in the default set.  lasy: 8 agree, 6 gains, 1 right; stopstoc `Fa` lasy9 against lasy10 at 0.9X is a tie (r 0.000 both, same pixels). |

## The wrong size

| Entry | Status |
|---|---|
| Bold one size too large ("cmbx12 not squat enough, go down to cmbx10") | Settled by shape in each corpus case, and the evidence runs both ways: zpr96-230-05-gallo `Fb` *is* cmbx12 (r 0.049, against cmbx10 at 1.2X r 0.102); diss `Fs` cmbx10 at 1.095X r 0.001 against cmbx9 r 0.035; dshandbook02 `FA` cmbx10 at 1.5X r 0.000 against cmbx8 r 0.094; number-sparse `Fn` cmbx8 r 0.000 against cmbx10 at 0.8X r 0.092. |
| cmsy footnote symbols one size off | 11 size disagreements with cmsy hints, all closer for psfix (BKK `Fp` cmsy6 r 0.038 against cmsy7 r 0.208, ...).  No cmsy hint is named outside cmsy. |
| cmex one size off | praaa56pp `Fx` cmex10 at 1.2X r 0.000 against cmex8 at 1.728X r 0.501; 1997-24 `Fi` a tie. |

## The wrong font for a few symbols

These are the fonts with one to three characters, where widths can't
decide.  Shape comparison is what addresses them: a rival that draws
something else, like a centred dot against an asterisk, is far from the
original's ink, while the sure fonts fit at a median r of 0.04 to 0.09.
When a rival is close, psfix reports an *identity* doubt and names the
glyphs (for example `one/asteriskmath`).

| Entry (what pkfix-helper chose → what it was) | Status |
|---|---|
| `*` and `†` footnote marks as cmex10, cmr6 or cmtt8 → cmsy10, cmsy7, cmsy8 | By shape.  In the corpus no cmsy hint is named outside cmsy (above). |
| 1 → ∞ (cmsy10) | By shape; unchecked. |
| Γ (cmr or cmbxti) → cmsy6, cmsy9 at 1.2X | By shape; unchecked. |
| ˇ → ≥ (cmti12 → cmsy8) | By shape; unchecked. |
| ▷ → `*`, ∈ → □ (lasy → cmsy10) | By shape; unchecked. |
| script S (cmbsy) → ∪ in cmex10 | By shape; unchecked. |
| fraktur F (cmsy) → `=` in cmr5 | By shape; unchecked. |
| ≤ (cmmi) → ⊊ in msbm7 | By shape; unchecked. |
| { (cmex) → ⊊ in msbm10 | By shape; unchecked. |
| "big should be bold instead" (cmbx10) | GrMcC-apal96 `Fe` (2 characters): rendering favours psfix's roman, cmr10 at 1.44X r 0.121, against the hint cmbx12 r 0.378 (cmbx10 at 1.2X r 0.384). |

## Close siblings at the same size

| Entry | Status |
|---|---|
| cmsl10 at 1X instead of cmr8 at 1.2X | By shape: the slanted cases above. |
| cmbxsl10 instead of cmbx10 at 1.1X | By shape, and the family prior prefers cmbx.  Unchecked. |
| cmsl12 instead of cmr12 ("close enough not to trigger a warning") | By shape.  The reverse also occurs: 1998_MO_R_2 `Fa` (one character) is cmmi10 at 1.728X r 0.105, against the hint cmsl12 r 0.233 (cmsl10 at 1.728X r 0.220). |

## Remaining work

The "unchecked" entries have no corpus case.  Each could become an
offline test: a small TeX file, run through dvips with the
`DVIPSBitmapFont` comments removed, so that the fixture can be shared
(see `notes/improvements.md`).
