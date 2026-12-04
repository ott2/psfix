import unittest

from psfix import gf


def pre() -> bytes:
    return bytes([gf.PRE, 131, 0])


def boc(code, min_m, max_m, min_n, max_n) -> bytes:
    out = bytes([gf.BOC])
    for v in (code, -1, min_m, max_m, min_n, max_n):
        out += v.to_bytes(4, "big", signed=True)
    return out


class GFTest(unittest.TestCase):
    def test_paint_skip_and_new_row(self):
        # A 4 x 4 box, rows from the top: "#..#", "####", blank, ".##."
        # Each character starts painting white.
        body = bytes([
            0, 1, 2, 1,               # white 0, black 1, white 2, black 1
            gf.NEW_ROW_0 + 0, 4,      # new row, starting black: black 4
            gf.SKIP0 + 1, 1,          # down 2 rows (one left blank), white
            1, 2,                     # white 1, black 2
        ])
        data = pre() + boc(65, -1, 2, -1, 2) + body + bytes([gf.EOC, gf.POST])
        g = gf.parse(data)[65]
        self.assertEqual(g.image.text().split("\n"), ["#..#", "####", "....", ".##."])
        self.assertEqual((g.hoff, g.voff), (1, 3))

    def test_boc1_and_long_paint(self):
        data = (pre() + bytes([gf.BOC1, 66, 9, 9, 0, 0])   # 10 wide, 1 high
                + bytes([gf.PAINT1, 0, gf.PAINT1, 10, gf.EOC, gf.POST]))
        g = gf.parse(data)[66]
        self.assertEqual(g.image.text(), "#" * 10)

    def test_specials_are_skipped(self):
        data = (pre() + bytes([gf.XXX1, 3]) + b"abc" + bytes([gf.YYY, 0, 0, 0, 1, gf.NO_OP])
                + bytes([gf.BOC1, 1, 0, 0, 0, 0, 0, 1, gf.EOC, gf.POST]))
        self.assertEqual(gf.parse(data)[1].image.text(), "#")

    def test_errors(self):
        with self.assertRaises(gf.GFError):
            gf.parse(b"\x00\x01")
        with self.assertRaises(gf.GFError):
            gf.parse(pre() + bytes([gf.BOC1, 1, 0, 0, 0, 0, 1]))       # no eoc
        with self.assertRaises(gf.GFError):
            gf.parse(pre() + bytes([gf.BOC1, 1, 0, 0, 0, 0, 0, 5, gf.EOC]))  # paints outside


if __name__ == "__main__":
    unittest.main()
