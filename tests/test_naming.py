import contextlib
import fnmatch
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from psfix import candidates, cli, dvips, explain, match, naming
from psfix.mapping import parse_mapping
from tests.fixtures import dvips_file, font_def
from tests.test_match import ROMAN, ROMAN9, SANS, SLANTED, font_from

TFMS = {t.name: t for t in (ROMAN, SLANTED, SANS)}


def fake_find(pattern):
    return [t for n, t in sorted(TFMS.items()) if fnmatch.fnmatchcase(n, pattern)]


def fake_set(include=(), exclude=(), dirs=()):
    return [t for n, t in sorted(TFMS.items()) if not any(fnmatch.fnmatchcase(n, x) for x in exclude)]


def document(*fonts_and_comments) -> bytes:
    return dvips_file("\n".join(font_def(f, c) for f, c in fonts_and_comments))


class ReuseTest(unittest.TestCase):
    def test_no_swaps(self):
        small, large = font_from(ROMAN9, 1.095, codes=[65], fid="Fa"), font_from(ROMAN, fid="Fb")
        a = match.Match(small, [self.scored(ROMAN9, 1.095, 1.0)], "sure", alike=[self.scored(ROMAN, 1.0, 1.2)])
        b = match.Match(large, [self.scored(ROMAN, 1.0, 1.0)], "sure", alike=[self.scored(ROMAN9, 1.095, 1.2)])
        alts = naming.fewer_fonts([(small, a, "xr9", True), (large, b, "xr10", True)])
        self.assertEqual([str(x.cand) if x else None for x in alts], ["xr10 @ 1X", None])

    """Among look-alikes, a TFM the document already uses (Andras)."""

    def scored(self, t, mag, total):
        return match.Scored(candidates.Candidate(t, mag), total, 0.0, 1, 0)

    def test_reuse(self):
        best = self.scored(ROMAN9, 1.095, 1.0)              # xr9 at 9.855pt
        alike = self.scored(ROMAN, 1.0, 1.4)                # xr10 at 10pt draws the same
        m = match.Match(font_from(ROMAN, codes=[65]), [best], "sure", alike=[alike])
        self.assertIs(naming.reuse(m, {"xr10", "xss10"}), alike)
        self.assertIsNone(naming.reuse(m, {"xss10"}))            # xr10 not used either
        self.assertIsNone(naming.reuse(m, {"xr9", "xr10"}))      # the best's TFM is used already
        self.assertIsNone(naming.reuse(match.Match(m.font, [best], "sure"), {"xr10"}))   # no look-alike
        fitted = self.scored(ROMAN, 0.9855, 1.2)            # same size, but a fitted scale
        self.assertIsNone(naming.reuse(match.Match(m.font, [best], "sure", alike=[fitted]), {"xr10"}))
        far = self.scored(ROMAN, 0.9, 1.2)                  # xr10 at 9pt: 9% smaller in the PDF
        m = match.Match(m.font, [best], "sure", alike=[far])
        self.assertIsNone(naming.reuse(m, {"xr10"}))


@mock.patch.object(candidates, "find_tfms", fake_find)
@mock.patch.object(candidates, "tfm_set", fake_set)
@mock.patch.object(candidates, "extended_for", lambda *a, **k: [])
@mock.patch.object(explain, "has_type1", lambda name: True)
class NamingTest(unittest.TestCase):
    def name(self, data, map_text="", **kw):
        dvi = dvips.parse(data)
        return {n.font.key: n for n in naming.name_fonts(dvi, parse_mapping(map_text), shapes=False, **kw)}

    def test_comment_is_used_and_snapped(self):
        data = document((font_from(SANS, 1.095), "xss10 10.95 26"))
        n = self.name(data)["Fa"]
        self.assertEqual((n.source, n.status, str(n.cand)), ("comment", "sure", "xss10 @ 1.095X"))
        self.assertTrue(n.substitute)

    def test_comment_naming_an_uninstalled_font_falls_back_to_a_guess(self):
        n = self.name(document((font_from(SANS), "nosuch10 10 26")))["Fa"]
        self.assertEqual((n.source, n.status, n.cand.name, n.missing), ("guess", "sure", "xss10", "nosuch10"))
        self.assertIn("not installed", n.reason)
        self.assertTrue(any("not installed here" in x for x in n.notes))

    def test_guess(self):
        n = self.name(document((font_from(SANS), None)))["Fa"]
        self.assertEqual((n.source, n.status, n.cand.name), ("guess", "sure", "xss10"))

    def test_twins_are_weak_and_kept(self):
        n = self.name(document((font_from(ROMAN), None)))["Fa"]
        self.assertEqual(n.status, "weak")
        self.assertFalse(n.substitute)

    def test_accept_weak(self):
        n = self.name(document((font_from(ROMAN), None)), accept_weak=True)["Fa"]
        self.assertTrue(n.accepted and n.substitute)

    def test_map_wins_over_comment(self):
        data = document((font_from(SANS), "xss10 10 26"))
        n = self.name(data, '[fonts]\nFa = "keep"')["Fa"]
        self.assertEqual((n.source, n.status), ("map", "keep"))
        self.assertFalse(n.substitute)

    def test_map_exact(self):
        n = self.name(document((font_from(ROMAN), None)), '[fonts]\nFa = "xsl10 @ 10pt"')["Fa"]
        self.assertEqual((n.source, n.status, str(n.cand)), ("map", "sure", "xsl10 @ 1X"))
        self.assertIn("26/26", n.reason)

    def test_map_unknown_font(self):
        n = self.name(document((font_from(ROMAN), None)), '[fonts]\nFa = "nosuch10 @ 1X"')["Fa"]
        self.assertEqual(n.status, "none")

    def test_map_alternatives_are_chosen_by_evidence(self):
        n = self.name(document((font_from(SANS), None)), '[fonts]\nFa = "xr10 | xss10"')["Fa"]
        self.assertEqual((n.source, n.cand.name, n.status), ("map", "xss10", "sure"))

    def test_figure_font_key(self):
        data = dvips_file(font_def(font_from(SANS)) + "\n%%BeginDocument: fig.ps\n"
                          + font_def(font_from(ROMAN)) + "\n%%EndDocument")
        names = self.name(data, '[fonts]\n"doc1/Fa" = "keep"')
        self.assertEqual(names["Fa"].source, "guess")
        self.assertEqual(names["doc1/Fa"].status, "keep")

    def test_extended_set_only_when_default_fonts_leave_doubt(self):
        calls = []

        def ext(font, *a, **k):
            calls.append(font.id)
            return []
        with mock.patch.object(candidates, "extended_for", ext):
            self.name(document((font_from(SANS, fid="Fa"), None)))      # sure: not searched
            self.assertEqual(calls, [])
            self.name(document((font_from(ROMAN, fid="Fb"), None)))     # weak, but fits too well
            self.assertEqual(calls, [])                                  # for any extended font
            self.name(document((font_from(ROMAN, fid="Fb", bump=(65, 66)), None)))   # weak: searched
            self.assertEqual(calls, ["Fb"])

    @mock.patch.dict(TFMS, {"xr10": ROMAN, "xr9": ROMAN9, "xss10": SANS}, clear=True)
    def test_sizes_of_sure_fonts_settle_a_small_font(self):
        one = font_from(ROMAN, codes=[65], fid="Fb")
        n = self.name(document((one, None)))["Fb"]
        self.assertEqual(n.status, "weak")                          # xr9 at 9.855pt fits as well
        names = self.name(document((font_from(SANS, fid="Fa"), None), (one, None)))
        self.assertEqual((names["Fa"].status, names["Fb"].status), ("sure", "sure"))
        self.assertEqual(str(names["Fb"].cand), "xr10 @ 1X")
        self.assertIn("sizes and families of the document's sure fonts", names["Fb"].reason)

    def test_least_certain_first(self):
        names = self.name(document((font_from(SANS, fid="Fa"), None), (font_from(ROMAN, fid="Fb"), None)))
        order = [n.font.key for n in naming.least_certain_first(list(names.values()))]
        self.assertEqual(order, ["Fb", "Fa"])


@mock.patch.object(candidates, "find_tfms", fake_find)
@mock.patch.object(candidates, "tfm_set", fake_set)
@mock.patch.object(candidates, "extended_for", lambda *a, **k: [])
@mock.patch.object(explain, "has_type1", lambda name: True)
class CliTest(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_fonts_and_starter_map(self):
        with tempfile.TemporaryDirectory() as d:
            ps = Path(d) / "doc.ps"
            ps.write_bytes(document((font_from(SANS, fid="Fa"), None), (font_from(ROMAN, fid="Fb"), None)))
            out_map = Path(d) / "doc.psfix.toml"
            code, out, _ = self.run_cli("fonts", str(ps), "--no-shapes", "--write-map", str(out_map))
            self.assertEqual(code, cli.EXIT_UNSURE)
            self.assertIn("1 sure, 1 weak", out)
            text = out_map.read_text()
            self.assertIn('\nFa = "xss10 @ 1X"', text)
            self.assertIn('\n# Fb = "x', text)
            # Accepting the weak guess by uncommenting it settles the document.
            out_map.write_text(text.replace("# Fb = ", "Fb = "))
            code, out, _ = self.run_cli("fonts", str(ps), "--no-shapes")
            self.assertEqual(code, cli.EXIT_OK)
            self.assertIn("2 sure", out)

    def test_write_map_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            ps = Path(d) / "doc.ps"
            ps.write_bytes(document((font_from(SANS), None)))
            (Path(d) / "m.toml").write_text("")
            code, _, err = self.run_cli("fonts", str(ps), "--no-shapes", "--write-map", str(Path(d) / "m.toml"))
            self.assertEqual(code, cli.EXIT_ERROR)
            self.assertIn("--force", err)

    def test_refused(self):
        with tempfile.TemporaryDirectory() as d:
            ps = Path(d) / "x.ps"
            ps.write_bytes(b"%!PS-Adobe-3.0\n%%Creator: not dvips\nshowpage\n")
            code, _, err = self.run_cli("fonts", str(ps))
            self.assertEqual(code, cli.EXIT_ERROR)
            self.assertIn("refused", err)

    def test_bad_map(self):
        with tempfile.TemporaryDirectory() as d:
            ps = Path(d) / "doc.ps"
            ps.write_bytes(document((font_from(SANS), None)))
            (Path(d) / "doc.psfix.toml").write_text('[fonts]\nFa = "cmr10 @"\n')
            code, _, err = self.run_cli("fonts", str(ps), "--no-shapes")
            self.assertEqual(code, cli.EXIT_ERROR)
            self.assertIn("fonts.Fa", err)


if __name__ == "__main__":
    unittest.main()
