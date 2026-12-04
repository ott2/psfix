# psfix

Turn PostScript from old versions of dvips, which embed TeX fonts as
low-resolution bitmaps, into PDFs that use the scalable Type 1 fonts.

Work in progress.  MIT licence.  Needs Python 3.11 or later and TeX Live
(`kpsewhich`, `mf`); no Python packages.

## Naming the fonts

    python3 -m psfix fonts FILE.ps [--map M.toml ...] [--write-map OUT.toml]

lists every bitmap font with the name psfix gives it, where the name came
from (a mapping file, dvips's own comment, or a guess), and how sure it
is, least certain first.  Guesses use the character widths and ink boxes
against every TFM in TeX's font tree, then compare glyph shapes with
Metafont renderings (cached under `~/.cache/psfix`).  Only fonts named
with good evidence will be replaced; weak guesses are flagged.

`--write-map` writes a starter mapping file (TOML): sure fonts set, weak
guesses commented out.  Edit it, save it as `FILE.psfix.toml` beside the
input, and rerun.  See `notes/phase1-proposal.md` for the format.

Rewriting the PostScript and making the PDF (`psfix fix`) come next.

## Acknowledgements

psfix is a new implementation, inspired by:

- **pkfix**, by Heiko Oberdiek;
- **pkfix-helper**, by Scott Pakin;
- Andras Salamon's wrapper scripts and notes, kept in `reference/`.

pkfix and pkfix-helper are distributed with TeX Live under the LaTeX
Project Public License.  psfix contains no code from them.
