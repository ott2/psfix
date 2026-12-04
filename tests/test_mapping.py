import tempfile
import unittest
from pathlib import Path

from psfix import mapping
from psfix.mapping import Alternative, MappingError, parse_mapping, parse_spec


class SpecTest(unittest.TestCase):
    def test_forms(self):
        self.assertTrue(parse_spec("keep").keep)
        self.assertTrue(parse_spec(" KEEP ").keep)
        self.assertEqual(parse_spec("cmr17 @ 20.74pt").alternatives, (Alternative("cmr17", 20.74, None),))
        self.assertEqual(parse_spec("cmsy10@1.2X").alternatives, (Alternative("cmsy10", None, 1.2),))
        self.assertEqual(parse_spec("cmsy10 @ 1.2x").alternatives[0].mag, 1.2)
        self.assertEqual(parse_spec("cmsy*").alternatives, (Alternative("cmsy*"),))
        self.assertEqual(parse_spec("cmbx10 @ *").alternatives, (Alternative("cmbx10"),))
        self.assertEqual([a.pattern for a in parse_spec("cmsl10 | cmr10").alternatives], ["cmsl10", "cmr10"])

    def test_exactness(self):
        self.assertTrue(parse_spec("cmr10 @ 1X").alternatives[0].is_exact)
        self.assertFalse(parse_spec("cmr10").alternatives[0].is_exact)
        self.assertFalse(parse_spec("cmr* @ 1X").alternatives[0].is_exact)

    def test_round_trip(self):
        for text in ("keep", "cmr17 @ 20.74pt", "cmsy10 @ 1.2X", "cmsl10 | cmr10 @ 1X"):
            self.assertEqual(str(parse_spec(text)), text)

    def test_errors(self):
        for bad in ("", "cmr10 @", "cmr10 @ 12", "cmr10 @ 0pt", "cmr 10", "a | ", "x;y"):
            with self.subTest(bad=bad), self.assertRaises(MappingError):
                parse_spec(bad)


class MappingTest(unittest.TestCase):
    def test_parse(self):
        m = parse_mapping('''
            [fonts]
            Fa = "keep"
            "doc1/Fa" = "cmr8 @ 1X"
            [candidates]
            include = ["wncyr*"]
            exclude = ["icm*"]
            magnifications = [1, 1.095]
        ''')
        self.assertTrue(m.fonts["Fa"].keep)
        self.assertEqual(str(m.fonts["doc1/Fa"]), "cmr8 @ 1X")
        self.assertEqual(m.include, ("wncyr*",))
        self.assertEqual(m.exclude, ("icm*",))
        self.assertEqual(m.magnifications, (1.0, 1.095))

    def test_errors(self):
        for bad in ('[font]\nFa = "keep"', '[fonts]\nFa = 3', '[fonts]\nFa = "cmr10 @"',
                    '[candidates]\ninclude = "cm*"', '[candidates]\nmagnifications = [0]',
                    '[candidates]\nmagnification = [1]', 'fonts = 1', '[fonts\n'):
            with self.subTest(bad=bad), self.assertRaises(MappingError):
                parse_mapping(bad)

    def test_later_files_win(self):
        a = parse_mapping('[fonts]\nFa = "cmr10"\nFb = "keep"\n[candidates]\ninclude = ["x*"]')
        b = parse_mapping('[fonts]\nFa = "cmsl10"\n[candidates]\ninclude = ["y*"]')
        a.update(b)
        self.assertEqual(str(a.fonts["Fa"]), "cmsl10")
        self.assertTrue(a.fonts["Fb"].keep)
        self.assertEqual(a.include, ("x*", "y*"))

    def test_document_map_path(self):
        for name in ("foo.ps", "foo.ps.gz", "foo"):
            self.assertEqual(mapping.document_map_path(Path("/d") / name), Path("/d/foo.psfix.toml"))

    def test_load_reads_the_document_file_last(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "doc.psfix.toml").write_text('[fonts]\nFa = "cmsl10"\n')
            (d / "series.toml").write_text('[fonts]\nFa = "cmr10"\nFb = "keep"\n')
            m = mapping.load(d / "doc.ps", [d / "series.toml"])
            self.assertEqual(str(m.fonts["Fa"]), "cmsl10")
            self.assertTrue(m.fonts["Fb"].keep)

    def test_toml_key(self):
        self.assertEqual(mapping.toml_key("Fa"), "Fa")
        self.assertEqual(mapping.toml_key("doc1/Fa"), '"doc1/Fa"')


if __name__ == "__main__":
    unittest.main()
