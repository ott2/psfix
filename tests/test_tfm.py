import struct
import unittest

from psfix import tfm


def fix(x: float) -> int:
    return round(x * (1 << 20)) & 0xFFFFFFFF


def make_tfm(design_size: float, chars: dict[int, tuple[float, float, float]],
             checksum: int = 0x12345678) -> bytes:
    """A minimal TFM: chars maps code -> (width, height, depth) in design units."""
    widths = [0.0] + sorted({c[0] for c in chars.values()})
    heights = [0.0] + sorted({c[1] for c in chars.values()} - {0.0})
    depths = [0.0] + sorted({c[2] for c in chars.values()} - {0.0})
    bc, ec = min(chars), max(chars)
    lh = 2
    nw, nh, nd = len(widths), len(heights), len(depths)
    ni = nl = nk = ne = 0
    np_ = 0
    lf = 6 + lh + (ec - bc + 1) + nw + nh + nd + ni + nl + nk + ne + np_
    out = struct.pack(">12H", lf, lh, bc, ec, nw, nh, nd, ni, nl, nk, ne, np_)
    out += struct.pack(">2I", checksum, fix(design_size))
    for code in range(bc, ec + 1):
        if code in chars:
            w, h, d = chars[code]
            info = (widths.index(w) << 24) | (heights.index(h) << 20) | (depths.index(d) << 16)
        else:
            info = 0
        out += struct.pack(">I", info)
    for table in (widths, heights, depths):
        out += b"".join(struct.pack(">I", fix(v)) for v in table)
    return out


class TestParseTFM(unittest.TestCase):
    def setUp(self):
        self.data = make_tfm(10.0, {65: (0.75, 0.68, 0.0), 103: (0.5, 0.43, 0.19), 67: (0.72, 0.7, 0.0)})
        self.t = tfm.parse_tfm(self.data, "test10")

    def test_header(self):
        self.assertEqual(self.t.checksum, 0x12345678)
        self.assertAlmostEqual(self.t.design_size, 10.0)

    def test_missing_codes_are_absent(self):
        self.assertEqual(sorted(self.t.widths), [65, 67, 103])

    def test_dimensions_in_points(self):
        self.assertAlmostEqual(self.t.width_pt(65), 7.5, places=5)
        self.assertAlmostEqual(self.t.width_pt(65, scale=1.2), 9.0, places=5)
        self.assertAlmostEqual(self.t.height_pt(103), 4.3, places=5)
        self.assertAlmostEqual(self.t.depth_pt(103), 1.9, places=5)
        self.assertEqual(self.t.depth_pt(65), 0.0)

    def test_ignores_trailing_bytes(self):
        t = tfm.parse_tfm(make_tfm(10.0, {65: (0.5, 0.7, 0.0)}) + bytes(184), "padded")
        self.assertAlmostEqual(t.widths[65], 0.5)

    def test_rejects_truncated(self):
        with self.assertRaises(tfm.TFMError):
            tfm.parse_tfm(self.data[:-4], "bad")

    def test_rejects_garbage(self):
        with self.assertRaises(tfm.TFMError):
            tfm.parse_tfm(b"not a tfm file at all, no", "bad")


@unittest.skipUnless(tfm.find_tfm("cmr10"), "TeX's cmr10.tfm is not installed")
class TestInstalledTFM(unittest.TestCase):
    def test_cmr10(self):
        t = tfm.find_tfm("cmr10")
        self.assertAlmostEqual(t.design_size, 10.0)
        # Knuth, Computer Modern Typefaces: cmr10 "H" is 7.5pt wide.
        self.assertAlmostEqual(t.width_pt(ord("H")), 7.5, places=3)

    def test_missing_font(self):
        self.assertIsNone(tfm.find_tfm("no-such-font-psfix"))


if __name__ == "__main__":
    unittest.main()
