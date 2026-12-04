import gzip
import unittest

from psfix import dvips
from tests import fixtures as fx


class TestParse(unittest.TestCase):
    def test_header(self):
        f = dvips.parse(fx.dvips_file(fx.TWO_FONTS, resolution=300))
        self.assertEqual(f.resolution, (300, 300))
        self.assertTrue(f.creator.startswith("dvips 5.58"))
        self.assertFalse(f.compressed)
        self.assertFalse(f.has_comments)

    def test_old_three_number_setup_line(self):
        data = fx.dvips_file(fx.TWO_FONTS, resolution=300).replace(
            b"TeXDict begin 39158280 55380996 1000 300 300 (test.dvi)\n@start",
            b"TeXDict begin 1000 300 300 @start")
        self.assertIn(b"TeXDict begin 1000 300 300 @start", data)
        f = dvips.parse(data)
        self.assertEqual(f.resolution, (300, 300))
        self.assertEqual(len(f.fonts), 2)

    def test_magnification(self):
        self.assertEqual(dvips.parse(fx.dvips_file(fx.TWO_FONTS)).mag, 1000)
        data = fx.dvips_file(fx.TWO_FONTS).replace(b" 1000 600 600 ", b" 1200 600 600 ")
        self.assertEqual(dvips.parse(data).mag, 1200)
        old = b"TeXDict begin 1200 300 300 @start"
        data = fx.dvips_file(fx.TWO_FONTS).replace(
            b"TeXDict begin 39158280 55380996 1000 600 600 (test.dvi)\n@start", old)
        self.assertEqual(dvips.parse(data).mag, 1200)

    def test_gzipped(self):
        f = dvips.parse(gzip.compress(fx.dvips_file(fx.TWO_FONTS)))
        self.assertEqual(len(f.fonts), 2)

    def test_fonts_and_codes(self):
        f = dvips.parse(fx.dvips_file(fx.TWO_FONTS))
        self.assertEqual([x.id for x in f.fonts], ["Fa", "Fb"])
        fa, fb = f.fonts
        self.assertEqual(fa.codes, [65, 66, 67])     # B is coded by I, after A
        self.assertEqual(fa.maxcode, 67)
        self.assertEqual(fb.codes, [42])

    def test_short_form_metrics(self):
        a = dvips.parse(fx.dvips_file(fx.TWO_FONTS)).fonts[0].glyphs[65]
        self.assertEqual((a.width, a.height, a.hoff, a.voff, a.dx), (8, 3, 0, 3, 40))
        self.assertEqual(a.bitmap, b"\xff\x81\xff")

    def test_negative_offset(self):
        b = dvips.parse(fx.dvips_file(fx.TWO_FONTS)).fonts[0].glyphs[66]
        self.assertEqual((b.hoff, b.voff, b.dx), (-1, 2, 20))

    def test_long_form_metrics(self):
        c = dvips.parse(fx.dvips_file(fx.TWO_FONTS)).fonts[0].glyphs[67]
        self.assertEqual((c.width, c.height, c.hoff, c.voff, c.dx), (300, 2, 5, 1, 260))
        self.assertEqual(c.bitmap, b"\xaa" * 4)

    def test_span_covers_definition(self):
        data = fx.dvips_file(fx.TWO_FONTS)
        fb = dvips.parse(data).fonts[1]
        text = data[fb.span[0]:fb.span[1]]
        self.assertTrue(text.startswith(b"/Fb 1 43 df"))
        self.assertTrue(text.endswith(b"E"))

    def test_comments(self):
        f = dvips.parse(fx.dvips_file(fx.COMMENTED))
        self.assertTrue(f.has_comments)
        fa, fb = f.fonts
        self.assertEqual(fa.comment, dvips.FontComment("cmr10", 10.0, 1))
        self.assertEqual(fb.comment, dvips.FontComment("cmsy10", 10.95, 1))

    def test_compressed_prologue_detected(self):
        f = dvips.parse(fx.dvips_file(fx.TWO_FONTS, procset="texc.pro"))
        self.assertTrue(f.compressed)

    def test_scaled_font(self):
        fonts = "/Fa 1 66 3 2 dfs" + fx.short_char(65, b"\xff", 8, 1, 0, 1, 40) + " E"
        fa = dvips.parse(fx.dvips_file(fonts)).fonts[0]
        self.assertAlmostEqual(fa.scale, 1.5)

    def test_fonts_in_included_document_get_a_scope(self):
        figure = ("\n%%BeginDocument: fig.eps\nTeXDict begin 1 1 1 600 600 @start\n"
                  "/Fa 1 66 df" + fx.short_char(65, b"\xff", 8, 1, 0, 1, 40) + " E\nend\n%%EndDocument\n")
        f = dvips.parse(fx.dvips_file(fx.TWO_FONTS, pages=figure))
        self.assertEqual([x.key for x in f.fonts], ["Fa", "Fb", "doc1/Fa"])


class TestRefuse(unittest.TestCase):
    def test_not_postscript(self):
        with self.assertRaises(dvips.NotDvipsError):
            dvips.parse(b"%PDF-1.4\n")

    def test_postscript_not_from_dvips(self):
        with self.assertRaises(dvips.NotDvipsError):
            dvips.parse(b"%!PS-Adobe-3.0\n%%Creator: Digipaper\n/foo {} def\nshowpage\n")

    def test_dvips_without_bitmap_fonts(self):
        with self.assertRaises(dvips.NotDvipsError):
            dvips.parse(fx.dvips_file(""))

    def test_count_mismatch(self):
        fonts = "/Fa 2 66 df" + fx.short_char(65, b"\xff", 8, 1, 0, 1, 40) + " E"
        with self.assertRaises(dvips.ParseError):
            dvips.parse(fx.dvips_file(fonts))

    def test_unterminated_font(self):
        fonts = "/Fa 1 66 df" + fx.short_char(65, b"\xff", 8, 1, 0, 1, 40)
        data = fx.dvips_file(fonts).replace(b"\nend\n%%EndProlog", b"\n%%EndProlog")
        with self.assertRaises(dvips.ParseError):
            dvips.parse(data)


if __name__ == "__main__":
    unittest.main()
