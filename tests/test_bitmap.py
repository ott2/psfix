import unittest

from psfix import bitmap, dvips
from psfix.bitmap import Image
from tests.fixtures import dvips_file, short_char


def op(code: int, arg: int = 0) -> int:
    return code * 18 + arg


class PlainTest(unittest.TestCase):
    def test_rows_are_padded_to_bytes(self):
        im = bitmap.decode_plain(3, 2, bytes([0b10100000, 0b01011111]))
        self.assertEqual(im.text(), "#.#\n.#.")

    def test_wide_rows(self):
        im = bitmap.decode_plain(10, 1, bytes([0xFF, 0b11000000]))
        self.assertEqual(im.text(), "#" * 10)

    def test_short_data_is_an_error(self):
        with self.assertRaises(dvips.ParseError):
            bitmap.decode_plain(9, 2, b"\x00\x00\x00")


class CompressedTest(unittest.TestCase):
    def test_every_operation(self):
        data = bytes([
            op(2, 1), 0xFF, 0x00, op(14),       # copy 2 bytes; end
            op(9, 1),                           # end again, and repeat once
            op(5, 0),                           # shift byte 0 left (255 -> 254); end
            op(7, 1),                           # skip 1, shift byte 1 right (0 -> 128); end
            op(11, 0), op(1, 0), 0x0F,          # clear 1; copy 1; end
            op(10, 0), op(8, 0), op(14),        # set 1; skip 1; end
            op(13, 0), 0x80, 0x01,              # copy 2; end
            op(0, 0), 0x3C, op(0, 0), 0x3C, op(14),  # copy 1, copy 1; end
            op(4, 0), op(6, 0), op(14),         # shift left, shift right; end
            op(3, 1), 0xFF, 0xFF,               # copy 2; end
            op(12, 0), 0x00, 0x00, op(14),      # copy 2 at 0; end
        ])
        im = bitmap.decode_compressed(16, 12, data)
        self.assertEqual(im.text().split("\n"), [
            "########........",
            "########........",
            "########........",
            "#######.........",
            "#######.#.......",
            "............####",
            "########....####",
            "#..............#",
            "..####....####..",
            ".####......####.",
            "################",
            "................",
        ])

    def test_skips(self):
        data = bytes([op(1, 2), 0xFF, op(13, 1), 0xF0, 0x0F])
        im = bitmap.decode_compressed(24, 2, data)
        self.assertEqual(im.text().split("\n"), [
            "................########",
            "........####........####"])

    def test_shift_edge_cases(self):
        # A blank byte gains an edge pixel, a full one loses one, and
        # otherwise the bit at the far edge is kept.
        data = bytes([op(5, 0), op(3, 0), 0x81, op(5, 0), op(7, 0),
                      op(3, 0), 0xFF, op(7, 0)])
        im = bitmap.decode_compressed(8, 6, data)
        self.assertEqual(im.text().split("\n"), [
            ".......#", "#......#", "......##", ".......#", "########", ".#######"])

    def test_padding_bits_are_dropped(self):
        im = bitmap.decode_compressed(4, 1, bytes([op(3, 0), 0xFF]))
        self.assertEqual(im.text(), "####")

    def test_truncated(self):
        with self.assertRaises(dvips.ParseError):
            bitmap.decode_compressed(8, 2, bytes([op(3, 0), 0xFF]))
        with self.assertRaises(dvips.ParseError):
            bitmap.decode_compressed(8, 1, bytes([op(3, 1), 0xFF]))

    def test_writing_past_the_row(self):
        with self.assertRaises(dvips.ParseError):
            bitmap.decode_compressed(8, 1, bytes([op(1, 1), 0xFF]))
        with self.assertRaises(dvips.ParseError):
            bitmap.decode_compressed(8, 1, bytes([op(5, 1)]))


class GlyphTest(unittest.TestCase):
    def test_decode_from_file(self):
        fonts = "/Fa 1 66 df" + short_char(65, bytes([0b01000000, 0b11100000]), 3, 2, 0, 2, 4) + " E"
        f = dvips.parse(dvips_file(fonts))
        im = bitmap.decode(f.fonts[0].glyphs[65], f.compressed)
        self.assertEqual(im.text(), ".#.\n###")

    def test_decode_compressed_file(self):
        fonts = "/Fa 1 66 df" + short_char(65, bytes([op(2, 0), 0xE0, op(9, 2)]), 3, 3, 0, 3, 4) + " E"
        f = dvips.parse(dvips_file(fonts, procset="texc.pro"))
        self.assertTrue(f.compressed)
        im = bitmap.decode(f.fonts[0].glyphs[65], f.compressed)
        self.assertEqual(im.text(), "###\n###\n###")


class ImageTest(unittest.TestCase):
    def test_text_round_trip(self):
        text = "..#.\n.##.\n...."
        self.assertEqual(Image.from_text(text).text(), text)

    def test_ink_box_and_crop(self):
        im = Image.from_text("....\n.##.\n..#.\n....")
        self.assertEqual(im.ink_box(), (1, 1, 3, 3))
        self.assertEqual(im.crop().text(), "##\n.#")
        self.assertEqual(im.ink, 3)

    def test_blank(self):
        im = Image.from_text("...\n...")
        self.assertIsNone(im.ink_box())
        self.assertEqual(im.crop().width, 0)

    def test_difference_ignores_placement(self):
        a = Image.from_text("##.\n.#.\n.#.")
        b = Image.from_text(".....\n...##\n....#\n....#")
        self.assertEqual(bitmap.difference(a, b), 0)

    def test_difference_counts_pixels(self):
        a = Image.from_text("###\n#.#\n###")
        b = Image.from_text("###\n###\n###")
        self.assertEqual(bitmap.difference(a, b), 1)

    def test_difference_of_different_sizes(self):
        a = Image.from_text("#")
        b = Image.from_text("##\n##")
        self.assertEqual(bitmap.difference(a, b), 3)


if __name__ == "__main__":
    unittest.main()
