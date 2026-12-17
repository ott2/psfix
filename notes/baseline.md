# Baseline: the existing pipeline on the corpus

Run 4 Dec 2026, following the steps of Andras's `pkfixhprob` script (paths fixed, in an
untracked scratch script): pkfix-helper 1.6 with `-v`, Andras's TFM cache,
`PERL_HASH_SEED=0`, `GS="gs -dSAFER"`; then pkfix 1.7; then
`ps2pdf -dSAFER`.  Contact sheets were rendered and compared by eye
(Claude, at 150–500 dpi).  For the two files with `DVIPSBitmapFont`
comments, pkfix-helper strips the comments and guesses anyway, so its
guesses can be scored against dvips's own names.

This is the score psfix has to beat.

## Summary

| File | dpi | Fonts | Named by comments | Wrong | How judged |
|---|---|---|---|---|---|
| TUB-Math-350-1993 | 300 | 27 | 0 | 4 | contact sheet |
| TUB-Math-550-1997 | 600 | 23 | 0 | 3 (+2 unclear) | contact sheet |
| UU-CS-1996-02 | 600 | 23 | 0 | 0 seen | contact sheet |
| RUU-CS-1992-12 (was inbox `1992-12`) | 600 | 20 | 0 | 2 | contact sheet |
| 1997-31 | 600 | 22 | 0 | 3 | contact sheet |
| Report-609-1998 | 600 | 15 | 15 | 3 | against comments |
| Report-611-1998 | 600 | 22 | 22 | 8 | against comments |
| 85-663 (not dvips) | – | 0 | – | – | refused |

Total: 23 wrong of 152 fonts (15%).  Every PDF ended with no Type 3 fonts,
so the wrong fonts are silently wrong.  Errors in fonts with comments
would not happen in practice: Andras uses his `pkf` script for those,
which passes the comment names straight through.  Those two files still
measure how well width matching works.

On 85-663, pkfix-helper stopped with "No Type 3 fonts were encountered"
(exit 255), and pkfix then failed for lack of an input file.  The refusal
is correct; the wrapper doesn't check for it.

## Wrong fonts

`n` is the number of characters used.  "Seen" is what the original
bitmaps show on the contact sheet.

| File | Font | n | Guess | Correct, or seen | Kind |
|---|---|---|---|---|---|
| 1997-31 | Fv | 20 | cmbx12 @1.44X (flagged poor) | thin large roman, like cmr17 | missing candidate |
| 1997-31 | Ff | 1 | cmmib10 @1.2X | large ∪ | few chars |
| 1997-31 | Fu | 1 | cmex10 @1.728X | large ∗ | few chars |
| RUU-CS-1992-12 | Ft | 14 | cmbx12 @1.44X (flagged poor) | thin large roman, like cmr17 | missing candidate |
| RUU-CS-1992-12 | Fr | 1 | cmex10 @1.2X | large ∗ | few chars |
| TUB-Math-350-1993 | Fi | 31 | cmr10 (tied with cmsl10) | slanted | width tie |
| TUB-Math-350-1993 | Fx | 2 | cmti8 | upright "12" | few chars |
| TUB-Math-350-1993 | Fa | 1 | cmbsy7 (⊣) | "A" | few chars |
| TUB-Math-350-1993 | Fc | 1 | cmssdc10 (sans O) | italic *O* | few chars |
| TUB-Math-550-1997 | Fh | 27 | cmr10 (tied with cmsl10) | slanted | width tie |
| TUB-Math-550-1997 | FC | 1 | cmsy5 (⊥) | ⋆ | few chars |
| TUB-Math-550-1997 | Fq | 1 | cmr6 (?) | ⋆ | few chars |
| Report-609-1998 | Fb | 1 | cmss10 @1.44X | cmsy10 | few chars |
| Report-609-1998 | Fd | 1 | cmsy8 | cmsy7 | few chars (size) |
| Report-609-1998 | Fj | 2 | cmbsy7 | cmsy9 | few chars |
| Report-611-1998 | FE | 2 | cmbsy6 | cmsy8 | few chars |
| Report-611-1998 | FF | 1 | cmex10 @1.44X | cmsy10 @1.2X | few chars |
| Report-611-1998 | Fg | 2 | cmmi5 | cmbx5 | few chars |
| Report-611-1998 | Fj | 1 | cmbx10 @1.44X | msam10 | few chars |
| Report-611-1998 | Fp | 3 | cmbsy5 | cmsy6 | few chars |
| Report-611-1998 | Fs | 1 | cmbsy7 | eusm10 | not a candidate |
| Report-611-1998 | Fx | 1 | cmr8 | eusm9 | not a candidate |
| Report-611-1998 | Fz | 2 | cmssdc10 @1.2X | cmmi6 | few chars |

Unclear at the resolution viewed: TUB-Math-550-1997 `Fz` (3 chars,
cmbx5 chosen) and `Fb` (1 char, a prime, cmsy6 chosen, score 0.26).

## Patterns

1. **Fonts with 1–3 characters** account for 19 of the 23.  Width alone
   can't identify a single character: dozens of candidates fit to within
   0.01.  The usual victims are footnote symbols (∗, †, ⋆) and isolated
   math symbols.
2. **Width ties** (cmr/cmsl, cmbx/cmbxsl, cmtt/cmsltt/cmitt/cmtcsc) were
   resolved by list order for 44 of the 152 fonts.  Within a tied group
   that picked the wrong member twice, when the text really was slanted;
   elsewhere the upright font was right, but only by list order.
3. **Missing candidates**: cmr17 at 20.74pt (LaTeX `\LARGE` in a 12pt
   document) is not in the list, so a bold font won with a "poor" score.
   eusm was absent altogether.
4. **Flagging**: only 2 of the 23 errors were flagged as poor matches.
   The other 21 had scores near zero.  Score alone doesn't show
   confidence; the gap to the runner-up and the number of characters do.

## Details per file

The full per-font table (best match, runner-up, score, character count)
is produced by `scratch/summarise_baseline.py` from the `-v` logs in
`scratch/baseline/*/helper.log` (untracked).
