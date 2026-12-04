import unittest

from psfix import match, shape
from psfix.bitmap import Image
from psfix.dvips import BitmapFont, Glyph
from psfix.gf import GFGlyph
from tests.test_match import DPI, ROMAN, SANS, SLANTED, font_from

UPRIGHT = Image.from_text("""
##..
##..
##..
####
##.#
##.#
""")
SLANT = Image.from_text("""
...##
...##
..##.
..####
.##..#
.##..#
""")
OTHER = Image.from_text("""
######
#....#
#....#
######
""")


def with_bitmaps(font: BitmapFont, image: Image) -> BitmapFont:
    """The font with every glyph's bitmap set to ``image`` (tex.pro layout)."""
    nbytes = (image.width + 7) // 8
    pad = nbytes * 8 - image.width
    data = b"".join((r << pad).to_bytes(nbytes, "big") for r in image.rows)
    glyphs = {c: Glyph(c, image.width, image.height, g.hoff, g.voff, g.dx, data)
              for c, g in font.glyphs.items()}
    return BitmapFont(font.id, font.nchars, font.maxcode, glyphs, font.span)


def renderer(drawings: dict[str, Image | None]):
    """A stand-in for render.render: every glyph of font NAME is drawings[NAME]."""
    calls = []

    def render(name, resolution, cache=None):
        calls.append((name, resolution))
        image = drawings.get(name)
        if image is None:
            return None
        return {c: GFGlyph(c, image, 0, 0) for c in range(256)}
    render.calls = calls
    return render


class RefineTest(unittest.TestCase):
    def refine(self, image, drawings, tfms=(ROMAN, SLANTED, SANS)):
        font = with_bitmaps(font_from(ROMAN), image)
        m = match.match_font(font, list(tfms), DPI)
        r = renderer(drawings)
        return shape.refine(m, False, DPI, renderer=r), r

    def test_twins_settled_by_shape(self):
        m, _ = self.refine(SLANT, {"xr10": UPRIGHT, "xsl10": SLANT, "xss10": OTHER})
        self.assertEqual(m.best.cand.name, "xsl10")
        self.assertEqual(m.status, "sure")
        m, _ = self.refine(UPRIGHT, {"xr10": UPRIGHT, "xsl10": SLANT, "xss10": OTHER})
        self.assertEqual(m.best.cand.name, "xr10")
        self.assertEqual(m.status, "sure")

    def test_identical_renderings_are_one_shape(self):
        m, _ = self.refine(UPRIGHT, {"xr10": UPRIGHT, "xsl10": UPRIGHT, "xss10": OTHER})
        self.assertEqual(m.status, "sure")
        self.assertNotIn("xsl10", [s.cand.name for s in m.ranked])

    def test_unknown_shape_keeps_the_doubt(self):
        m, _ = self.refine(UPRIGHT, {"xr10": UPRIGHT, "xss10": OTHER})   # xsl10 not drawable
        self.assertEqual(m.status, "weak")
        self.assertIn("xsl10", [s.cand.name for s in m.tied()])

    def test_undrawable_best_is_weak(self):
        m, _ = self.refine(UPRIGHT, {}, tfms=(ROMAN, SANS))
        self.assertEqual(m.status, "weak")
        self.assertIn("Metafont", m.reason)

    def test_poor_shape_is_weak(self):
        m, _ = self.refine(OTHER, {"xr10": UPRIGHT}, tfms=(ROMAN,))
        self.assertEqual(m.status, "weak")
        self.assertIn("shapes differ", m.reason)

    def test_renders_at_the_pk_resolution(self):
        _, r = self.refine(UPRIGHT, {"xr10": UPRIGHT}, tfms=(ROMAN,))
        self.assertIn(("xr10", 600), r.calls)

    def test_ratio(self):
        self.assertEqual(shape.ratio(UPRIGHT, UPRIGHT), 0.0)
        self.assertEqual(shape.ratio(UPRIGHT, None), 1.0)
        self.assertGreater(shape.ratio(UPRIGHT, SLANT), 0.2)


if __name__ == "__main__":
    unittest.main()
