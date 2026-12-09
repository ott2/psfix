import unittest

from psfix import type1
from psfix.bitmap import Image

CLEAR = (b"%!PS-AdobeFont-1.0: XTest 001\n/FontName /XTest def\n"
         b"/FontBBox {-10 -250 990 750 }readonly def\n"
         b"/Encoding 256 array\n0 1 255 {1 index exch /.notdef put} for\n"
         b"dup 65 /A put\ndup 97 /a put\ndup 300 /big put\nreadonly def\ncurrentfile eexec\n")
BINARY = bytes([0xde, 0xad, 0xbe, 0xef])


def segment(kind: int, body: bytes) -> bytes:
    return bytes([0x80, kind]) + len(body).to_bytes(4, "little") + body


class PfbTest(unittest.TestCase):
    def test_pfb_to_pfa(self):
        pfb = segment(1, CLEAR) + segment(2, BINARY) + segment(1, b"cleartomark\n") + b"\x80\x03"
        pfa = type1.pfb_to_pfa(pfb)
        self.assertTrue(pfa.startswith(CLEAR))
        self.assertIn(b"\ndeadbeef\n", pfa)
        self.assertTrue(pfa.endswith(b"cleartomark\n"))

    def test_pfa_passes_through(self):
        self.assertEqual(type1.pfb_to_pfa(CLEAR), CLEAR)

    def test_truncated(self):
        with self.assertRaises(type1.Type1Error):
            type1.pfb_to_pfa(segment(1, CLEAR)[:-5])

    def test_font_info(self):
        name, box, codes = type1.font_info(CLEAR)
        self.assertEqual((name, box, codes), ("XTest", (-10, -250, 990, 750), [65, 97]))

    def test_program(self):
        prog, codes, (w, h, x, y) = type1.program(CLEAR, 10.0, 720)
        self.assertEqual(codes, [65, 97])
        # 10 bp at 720 dpi: 100 px per em; the box spans 1000 x 1000 units.
        self.assertEqual((x, y), (3, 27))
        self.assertEqual((w, h), (99 + 3 + 2, 75 + 27 + 2))
        self.assertIn(b"/XTest findfont 10.00000 scalefont setfont", prog)
        self.assertTrue(prog.rstrip().endswith(b"97 g"))


class MapTest(unittest.TestCase):
    def test_parse_map(self):
        m = type1.parse_map(
            "% comment\n"
            "eurm7 EURM7 <eurm7.pfb\n"
            "eurm8 EURM7 <eurm7.pfb\n"
            "cmr10 CMR10 <[cm.enc <cmr10.pfb\n"
            'ptmr8r Times-Roman " TeXBase1Encoding ReEncodeFont " <8r.enc <utmr8a.pfb\n'
            "nofile Helvetica\n"
            "eurm7 OTHER <other.pfb\n")
        self.assertEqual(m, {"eurm7": "eurm7.pfb", "eurm8": "eurm7.pfb", "cmr10": "cmr10.pfb"})


class PbmTest(unittest.TestCase):
    def test_pages(self):
        page1 = b"P4\n# comment\n10 2\n" + bytes([0b10000000, 0b01000000, 0, 0])
        page2 = b"P4\n3 1\n" + bytes([0b10100000])
        a, b = type1.parse_pbm(page1 + page2)
        self.assertEqual(a.text(), "#........#\n..........")
        self.assertEqual(b.text(), "#.#")

    def test_truncated(self):
        with self.assertRaises(type1.Type1Error):
            type1.parse_pbm(b"P4\n10 2\n\x00")

    def test_glyphs_and_cache_round_trip(self):
        page = Image.from_text("""
.....
.##..
.##..
.....
""")
        blank = Image(5, 4, (0, 0, 0, 0))
        glyphs = type1.glyphs_from_pages([page, blank], [65, 32], origin=(0, 1))
        g = glyphs[65]
        self.assertEqual(g.image.text(), "##\n##")
        self.assertEqual((g.hoff, g.voff), (-1, 2))
        self.assertEqual(glyphs[32].image.width, 0)
        again = type1.loads(type1.dumps(glyphs))
        self.assertEqual(again[65], g)
        self.assertEqual(again[32].image.ink, 0)

    def test_page_count_must_match(self):
        with self.assertRaises(type1.Type1Error):
            type1.glyphs_from_pages([], [65], (0, 0))


if __name__ == "__main__":
    unittest.main()
