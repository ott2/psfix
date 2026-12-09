import tempfile
import unittest
from pathlib import Path

from psfix import profile
from tests.test_match import DPI, WIDTHS_A, WIDTHS_B, font_from, tfm
from tests.test_tfm import make_tfm


def chars(widths):
    return {c: (w, 0.7, 0.0) for c, w in widths.items()}


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "fonts/tfm/public/a").mkdir(parents=True)
        (root / "fonts/source/public/a").mkdir(parents=True)
        (root / "fonts/tfm/public/a/xr10.tfm").write_bytes(make_tfm(10.0, chars(WIDTHS_A)))
        (root / "fonts/tfm/public/a/xss10.tfm").write_bytes(make_tfm(10.0, chars(WIDTHS_B)))
        (root / "fonts/tfm/public/a/novf10.tfm").write_bytes(make_tfm(10.0, chars(WIDTHS_A)))
        (root / "fonts/tfm/public/a/xt1.tfm").write_bytes(make_tfm(10.0, chars(WIDTHS_B)))
        (root / "ls-R").write_text(
            "% ls-R -- filename database\n\n./fonts/tfm/public/a:\nxr10.tfm\nxss10.tfm\nnovf10.tfm\nxt1.tfm\n\n"
            "./fonts/source/public/a:\nxr10.mf\nxss10.mf\n")
        self.root = root

    def tearDown(self):
        self.tmp.cleanup()

    def test_universe_is_metafont_or_type1(self):
        files = profile.read_ls_r(self.root)
        self.assertEqual(files["tfm"]["xr10"], self.root / "fonts/tfm/public/a/xr10.tfm")
        u = profile.universe([files], {"xt1": "xt1.pfb"})
        self.assertEqual(sorted(u), ["xr10", "xss10", "xt1"])          # not novf10

    def test_round_trip_and_tfm(self):
        p = profile.build(profile.universe([profile.read_ls_r(self.root)], {}))
        again, stamp = profile.loads(profile.dumps(p, "s1"))
        self.assertEqual(stamp, "s1")
        self.assertEqual([e.name for e in again.entries], ["xr10", "xss10"])
        t = again.tfm("xr10")
        self.assertTrue(t.extended)
        self.assertEqual(sorted(t.widths), sorted(WIDTHS_A))
        self.assertAlmostEqual(t.widths[65], WIDTHS_A[65], places=5)
        self.assertAlmostEqual(t.heights[65], 0.7, places=5)

    def test_shortlist(self):
        p = profile.build(profile.universe([profile.read_ls_r(self.root)], {}))
        for mag in (1.0, 1.37, 2.074):
            font = font_from(tfm("x", 10.0, WIDTHS_A), mag)
            glyphs = [(g.code, g.dx) for g in font.glyphs.values()]
            with self.subTest(mag=mag):
                self.assertEqual(p.shortlist(glyphs, DPI), ["xr10"])
        self.assertEqual(p.shortlist(glyphs, DPI, skip=frozenset({"xr10"})), [])
        self.assertEqual(p.shortlist([(200, 40)], DPI), [])             # no font has code 200
        self.assertEqual(p.shortlist([(65, 40)], DPI), ["xr10", "xss10"])   # one glyph fits anything


if __name__ == "__main__":
    unittest.main()
