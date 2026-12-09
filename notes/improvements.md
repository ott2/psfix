# Ideas for later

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
- **Context prior.**  A family already named with confidence elsewhere in
  the document (cmr at 11pt) makes its relatives likelier for the small
  fonts.  A per-document prior would help one- and two-character fonts.
- **EC fonts** (ecrm1000, T1 encoding) are not in the default candidates;
  no corpus file needed them.  Add them if a late-1990s file does.
- **Non-Latin and other fonts** (fasc6a: chess, dvng, tamil, arab, ...)
  are found with `[candidates] include`; a series file for such
  documents could ship as an example.
- **Speed.**  Matching is about 0.1 s per font with a warm cache; a cold
  cache renders about 3000 GF files for the whole corpus (6 min).
  Rendering only the characters used (a small driver file for mf) would
  cut that.
- **1.1X versus 1.095X.**  Some sites made fonts at 1.1 (660 dpi at 600),
  which fits 1996-02 better than \magstephalf; check whether a series
  prior for 1.1 settles fonts like 1996-02 `Fp` (75/86 escapements).
