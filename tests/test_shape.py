import unittest
from dataclasses import replace

from psfix import match, shape
from psfix.bitmap import Image
from psfix.dvips import BitmapFont, Glyph
from psfix.gf import GFGlyph
from tests.test_match import DPI, ROMAN, SANS, SLANTED, WIDTHS_A, font_from, tfm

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


def renderer(drawings: dict[str, Image | None], voffs: dict[int, int] | None = None):
    """A stand-in for render.render: every glyph of font NAME is drawings[NAME],
    with its top row at voffs[code] (0 if not given) above the baseline."""
    calls = []

    def render(name, resolution, cache=None, design_pt=None):
        calls.append((name, resolution))
        image = drawings.get(name)
        if image is None:
            return None
        return {c: GFGlyph(c, image, 0, (voffs or {}).get(c, 0)) for c in range(256)}
    render.calls = calls
    return render


class RefineTest(unittest.TestCase):
    def refine(self, image, drawings, tfms=(ROMAN, SLANTED, SANS)):
        font = with_bitmaps(font_from(ROMAN), image)
        m = match.match_font(font, list(tfms), DPI)
        r = renderer(drawings, {c: g.voff for c, g in font.glyphs.items()})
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

    def test_box_of_a_drawn_candidate_is_its_rendering(self):
        # A symbol whose TFM height is far above its ink (a centred dot):
        # the TFM makes the true font pay the box cap; its rendering puts
        # the ink where the original's is.  The rival's TFM box predicts
        # the ink, but it draws something else.
        dot = tfm("xsy10", 10.0, {65: WIDTHS_A[65]}, height=0.7)
        other = tfm("xmi10", 10.0, {65: WIDTHS_A[65]}, height=4 / 83.0)
        font = font_from(dot, codes=[65])
        font.glyphs[65] = replace(font.glyphs[65], voff=4, height=4)
        font = with_bitmaps(font, OTHER)
        m = match.match_font(font, [dot, other], DPI)
        self.assertEqual(m.best.cand.name, "xmi10")         # by the TFM boxes
        r = renderer({"xsy10": OTHER, "xmi10": UPRIGHT}, {65: 4})
        m = shape.refine(m, False, DPI, renderer=r)
        self.assertEqual((m.best.cand.name, m.status), ("xsy10", "sure"))
        self.assertEqual(m.best.box_cost, 0.0)

    def test_ink_box_cost(self):
        g = GFGlyph(65, OTHER, 0, 4)
        self.assertEqual(shape.ink_box_cost(OTHER, 4, g), 0.0)
        self.assertEqual(shape.ink_box_cost(OTHER, 3, g), 2 * shape.INK_BOX_COST[-1])
        self.assertEqual(shape.ink_box_cost(OTHER, 9, g), 2 * shape.INK_BOX_CAP)
        self.assertEqual(shape.ink_box_cost(OTHER, 4, None), 2 * shape.INK_BOX_CAP)
        # OTHER has ink 4 rows above the baseline, none below.  A tight TFM
        # box (the rendering on it) keeps the TFM's evidence: the original
        # one row lower falls inside the box, which TeX fonts rarely do.
        self.assertEqual(shape.ink_box_cost(OTHER, 3, g, (4.0, 0.0)),
                         match.box_cost(-1) + match.box_cost(1))
        # A TFM box far from the ink is not used: an exact rendering costs 0.
        self.assertEqual(shape.ink_box_cost(OTHER, 4, g, (9.0, 3.0)), 0.0)

    def test_unknown_shape_keeps_the_doubt(self):
        m, _ = self.refine(UPRIGHT, {"xr10": UPRIGHT, "xss10": OTHER})   # xsl10 not drawable
        self.assertEqual(m.status, "weak")
        self.assertIn("xsl10", [s.cand.name for s in m.tied()])

    def test_undrawable_best_is_weak(self):
        m, _ = self.refine(UPRIGHT, {}, tfms=(ROMAN, SANS))
        self.assertEqual(m.status, "weak")
        self.assertIn("no rendering", m.reason)

    def test_poor_shape_is_weak(self):
        m, _ = self.refine(OTHER, {"xr10": UPRIGHT}, tfms=(ROMAN,))
        self.assertEqual(m.status, "weak")
        self.assertIn("shapes differ", m.reason)

    def test_renders_at_the_pk_resolution(self):
        _, r = self.refine(UPRIGHT, {"xr10": UPRIGHT}, tfms=(ROMAN,))
        self.assertIn(("xr10", 600), r.calls)

    def test_lookalikes_are_one_shape(self):
        # Each candidate is one pixel off the original, in different places:
        # a tie, but substituting either looks the same.
        near_a = Image.from_text(UPRIGHT.text().replace("##..", "###.", 1))
        near_b = Image.from_text(UPRIGHT.text().replace("##..\n##..", "##..\n###.", 1))
        self.assertLess(shape.mean_ratio({0: near_a}, {0: near_b}), shape.LOOKALIKE)
        m, _ = self.refine(UPRIGHT, {"xr10": near_a, "xsl10": near_b, "xss10": OTHER})
        self.assertEqual(m.status, "sure")
        self.assertIn("looks the same", m.reason)

    def test_odd_size_with_matching_shapes_is_sure(self):
        font = with_bitmaps(font_from(ROMAN, 1.37), UPRIGHT)
        m = match.match_font(font, [ROMAN, SLANTED, SANS], DPI)
        self.assertEqual((m.status, m.kind), ("weak", "odd"))
        m = shape.refine(m, False, DPI, renderer=renderer({"xr10": UPRIGHT, "xsl10": SLANT, "xss10": OTHER}))
        self.assertEqual((m.status, m.best.cand.name), ("sure", "xr10"))
        self.assertAlmostEqual(m.best.cand.mag, 1.37, delta=0.005)
        self.assertIn("shapes match", m.reason)

    def test_rivals_are_drawn_beyond_the_first_pass(self):
        old = shape.MAX_RENDER
        shape.MAX_RENDER = 1
        try:
            m, r = self.refine(SLANT, {"xr10": UPRIGHT, "xsl10": SLANT, "xss10": OTHER})
        finally:
            shape.MAX_RENDER = old
        self.assertEqual((m.best.cand.name, m.status), ("xsl10", "sure"))
        self.assertEqual({c[0] for c in r.calls} & {"xr10", "xsl10"}, {"xr10", "xsl10"})

    def test_spent_budget_judges_undrawn_by_the_drawn_rivals(self):
        # Three metric twins; only two get drawn.  The undrawn one is
        # assumed no better than the drawn rival, not as good as the leader.
        third = tfm("xsl10b", 10.0, WIDTHS_A)
        old = shape.MAX_RENDER, shape.MAX_EXTRA
        shape.MAX_RENDER, shape.MAX_EXTRA = 1, 1
        try:
            m, r = self.refine(UPRIGHT, {"xr10": UPRIGHT, "xsl10": SLANT, "xsl10b": SLANT},
                               tfms=(ROMAN, SLANTED, third))
        finally:
            shape.MAX_RENDER, shape.MAX_EXTRA = old
        self.assertEqual(len(r.calls), 2)
        self.assertEqual((m.best.cand.name, m.status), ("xr10", "sure"))
        # Undrawable (not merely undrawn) twins still keep the doubt:
        # test_unknown_shape_keeps_the_doubt.

    def test_undrawable_extended_font_drops_out(self):
        twin = replace(SLANTED, name="xext10", extended=True)
        m, _ = self.refine(UPRIGHT, {"xr10": UPRIGHT, "xss10": OTHER}, tfms=(ROMAN, twin, SANS))
        self.assertEqual((m.best.cand.name, m.status), ("xr10", "sure"))
        self.assertNotIn("xext10", [s.cand.name for s in m.ranked])
        # A default font that cannot be drawn keeps the doubt instead:
        # test_unknown_shape_keeps_the_doubt.

    def test_ratio(self):
        self.assertEqual(shape.ratio(UPRIGHT, UPRIGHT), 0.0)
        self.assertEqual(shape.ratio(UPRIGHT, None), 1.0)
        self.assertGreater(shape.ratio(UPRIGHT, SLANT), 0.2)


if __name__ == "__main__":
    unittest.main()
