# Prior art: how pkfix and pkfix-helper work

Written from reading the sources (pkfix 1.7 of 2012, by Heiko Oberdiek;
pkfix-helper 1.6 of 2020, by Scott Pakin), 4 Dec 2026.  Both are LPPL.
This is a description of the approach, in our own words, for design
input.  psfix contains no code from either.

## The dvips file, as both tools see it

- A dvips file has a prologue (`%%BeginProcSet: tex.pro` or `texc.pro`,
  then others), then a block that starts `TeXDict begin W H MAG XRES YRES
  (file.dvi) @start` and holds the font definitions, then `%%EndProlog`,
  then the pages.
- Old dvips (up to 5.58 or so) gives `@start` five numbers; later ones add
  the DVI file name as a sixth argument.  dvips 5.399 gave three.
- Each bitmap font is a Type 3 font defined as
  `/Fa NCHARS MAXCODE+1 df` followed by its characters and ending in `E`.
  dvips names fonts `Fa`, `Fb`, ... `FA`, ...
- Each character is `<HEX>CODE D` (define code CODE), or `<HEX>I` (code is
  one more than the last).  `HEX` is the bitmap followed by five bytes:
  width and height of the bitmap in pixels, `128 - xoffset`,
  `yoffset + 127`, and the escapement `dx` in whole pixels.  Large
  characters use an array instead, `[<HEX> w h xo yo dx CODE D`, with the
  same five numbers last.  `texc.pro` (the "compressed" variant)
  run-length-encodes the bitmap but keeps the five trailing bytes.
- From dvips 5.62 or so, each font is wrapped in
  `%DVIPSBitmapFont: Fa cmr10 10 42` ... `%EndDVIPSBitmapFont`, giving the
  font id, TFM name, size in points, and number of characters.

## pkfix (Heiko Oberdiek)

pkfix needs the `%DVIPSBitmapFont` comments.  It does no guessing.

1. It reads the file line by line, copying lines through.  It notes
   the resolution from `%DVIPSParameters: dpi=...` and checks it against
   the `@start` arguments.  It warns if the creator is dvips 5.58 or
   older (no comments).
2. Inside the `TeXDict ... @start` block, it collects each commented
   bitmap font: id, TFM name, size, and the list of character codes used
   (got by deleting the hex strings and reading the `CODE D` / `I`
   sequence).  It checks the count against the comment.
3. For each font it writes a tiny DVI file by hand: one page that sets
   each used character in that font at that size.  It runs
   `dvips -Ppdf -G0 -D RES` on it, with `MKTEXPK=0` so no PK fonts get
   built.  From dvips's output it takes
   - the Type 1 font program (`%%BeginFont` ... `%%EndFont`), subset to
     the characters used;
   - any encoding procsets (`*.enc`);
   - the font definition after `@start` (`/Fa ... /CMR10 rf`), renaming
     the font id back to the original one.
4. If several bitmap fonts map to the same Type 1 font (cmr10 at 10pt and
   at 12pt, say), it runs dvips again on one DVI holding all of them, so
   the single embedded subset covers the union of characters
   ("merging").
5. At `%%EndProlog` it writes the encodings, `texps.pro` if missing, the
   Type 1 fonts, and the `@start` block with the bitmap definitions
   replaced by the new `rf` definitions.  A font that fails to convert
   keeps its bitmap.

So the rewriting step is: delegate to the installed dvips, which already
knows the map from TFM names to Type 1 fonts (`psfonts.map`, `-Ppdf`),
and splice its output in.

## pkfix-helper (Scott Pakin)

pkfix-helper adds the comments that pkfix needs, by guessing each font.

1. **Read and normalise.**  The whole file is read into memory.  The
   resolution is taken from `dpi=N`, `Resolution Ndpi`, or
   `%Feature: *Resolution N`, else 300 is assumed.
2. **Figures and sections.**  Bitmap fonts inside included documents
   (`%%BeginDocument`) or separate dvips sections (`%DVIPSBeginSection`)
   would clash with the main ones (each restarts at `Fa`).  It renames
   them (`Fa_1`, `Fa_S02`) and hoists their definitions into the main
   prologue, so pkfix sees one set.
3. **Characters used.**  A regular expression over `/NAME n m df ... E`
   gives each font's list of character codes.
4. **Measuring widths, by running the document.**  It builds a modified
   copy of the PostScript: the original prologue and font definitions,
   then a single page that, for each font, shows its characters with
   `kshow` and prints the current point after each one.  Ghostscript runs
   this; the printed positions give each character's advance in pixels,
   converted to TeX points by 72.27/dpi.
5. **Candidates.**  A fixed list of about 25 families (cmr, cmbx, cmtt,
   cmbsy, cmbxsl, cmcsc, cmex, cmitt, cmmi, cmmib, cmss, cmssbx, cmssi,
   cmsy, cmsl, cmsltt, cmti, cmb, lasy, lasyb, msam, msbm, cmbxti,
   cmssdc, cmtcsc), crossed with sizes in a fixed order "of decreasing
   likelihood": 10, 12, 10 at 1.095, 17 at 17.28pt, 9, 8, 7, 6, 5, then 10
   at the magsteps 1.2 ... 2.488, then 12 at 14.4 ... 24.88pt.  Users can
   add (`-i`) or exclude (`-x`, by regex) candidates.  TFM widths come
   from running `tftopl` and reading the property list; a cache file
   (`-C`) avoids doing this each time.
6. **Score.**  For each document font, most characters first, against
   each candidate: if the candidate lacks any used character, it is
   impossible.  Otherwise the score is the sum, over characters, of the
   squared difference between the measured width and the TFM width times
   the scale, in points.  Lowest score wins.  **Ties go to whichever
   candidate comes first in the list.**  A forced scale of `*` uses the
   least-squares best scale (Σ doc·tfm / Σ tfm²) without rounding.
7. **Overrides.**  `-f Fa=cmr10@1.2X` restricts the candidates for one
   font (and may use `*` for size or scale); `-k Fa` keeps a font as a
   bitmap; `-1` forbids reusing a TFM/scale pair.
8. **Warnings.**  A score of 1.0 or more is reported as "rather poor".
9. **Output.**  It wraps each font in `%DVIPSBitmapFont` comments with the
   chosen name and size (design size × scale), and patches the file so
   that pkfix accepts it: it changes the creator version to 5.62, adds
   the file name as the sixth `@start` argument (and redefines `@start`
   to drop it), adds `%DVIPSParameters: dpi=N`, and adds `%%EndProlog`
   if it is missing.
10. **Contact sheet.**  `--ps` writes a PostScript page that shows each
    font's used characters from the original bitmaps; `--tex` writes a
    plain TeX file that shows the same characters in the chosen fonts.
    The user compares the two by eye.

## Observations that shape psfix

- **Widths can be read, not measured.**  The escapement `dx` is in the
  file as data (step 4 above runs the document to find it).  Reading the
  five trailing bytes gives the same numbers with no PostScript
  execution, so there is no need to run untrusted code to get them.
- **The escapement is an integer.**  `dx` is a whole number of pixels,
  rounded when the PK font was made.  A candidate predicts exact
  integers: round(TFM width × scale × design size × dpi / 72.27).  The
  matcher can count characters that disagree, instead of summing
  squared errors in points.  The sum is not normalised: it grows with
  the number of characters and the size, so one threshold (1.0, or
  Andras's 0.6) means different things for different fonts.  *Inference,
  to be tested:* for the true font, almost every predicted escapement
  will be exact.
- **Widths cannot tell some fonts apart.**  cmr and cmsl, cmbx and
  cmbxsl, cmtt and cmsltt have identical widths.  For some character
  sets, cmr, cmss and cmssi agree too: in the baseline, a font using
  only `()+12345` tied between cmr8, cmss8, cmssi8 and cmsl8.  pkfix-helper settles these by list order,
  which is right for upright text and wrong for slanted text.  Only the
  glyph shapes (the bitmaps, which are also in the file) can decide.
- **Few characters, many fits.**  A font with one to three characters
  matches dozens of candidates almost perfectly.  The same code means
  different symbols in different fonts (code 63 is `?` in cmr, ⋆ in
  cmmi, ⊥ in cmsy), so a wrong pick shows a wrong symbol.
- **Candidate lists need to be generated, not fixed.**  For example,
  LaTeX's `\LARGE` at 12pt is cmr17 at 20.74pt (1.2X), which is not in
  the list.  Euler (eusm, eufm), bbm, wncyr and others are missing.

## Run-to-run variation in pkfix-helper

Andras ran pkfix-helper with `PERL_HASH_SEED=0` because without it the
choice between cmsl and cmr varied between runs; cmsl chosen for cmr was
the most common error he saw.  *Inference from the 1.6 source:* the
mismatch sum is sorted before adding, "for floating-point stability",
but the optimal scale for `@*` is summed in hash order.  With identical
widths for cmr and cmsl, the last bits of that scale, and so the
winner, can then depend on hash order.
