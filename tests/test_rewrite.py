import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from psfix import candidates, cli, dvips, naming, render, rewrite
from tests.fixtures import dvips_file, short_char
from tests.test_match import ROMAN
from tests.test_type1 import CLEAR

# Fa: A (65, escapement 62 px) and a (97, 40 px); Fb: code 3 only.
DOC = dvips_file("\n".join([
    "%DVIPSBitmapFont: Fa xr10 10 2",
    "/Fa 2 98 df" + short_char(65, b"\xff", 8, 1, 0, 1, 62) + short_char(97, b"\xf0", 4, 1, 0, 1, 40) + " E",
    "%EndDVIPSBitmapFont",
    "/Fb 1 4 df" + short_char(3, b"\x18", 8, 1, 0, 1, 25) + " E",
]))


def named(font, status="sure", mag=1.0):
    return naming.Naming(font, "guess", status, candidates.Candidate(ROMAN, mag), reason="test")


class WidthsTest(unittest.TestCase):
    def test_codes_255_down_to_0_with_runs_of_unused_codes(self):
        f = dvips.parse(DOC).fonts[0]
        self.assertEqual(rewrite.widths(f), "158[ 40 31[ 62 65[")

    def test_definition(self):
        f = dvips.parse(DOC).fonts[0]
        text = rewrite.definition(f, 83.022, "XTest")
        self.assertEqual(text, "/Fa 158[ 40 31[ 62 65[ {} 2 83.0220 /XTest rf")
        many = dvips.parse(dvips_file("/Fc 60 160 df" + "".join(
            short_char(c, b"\xff", 8, 1, 0, 1, 50) for c in range(100, 160)) + " E")).fonts[0]
        lines = rewrite.definition(many, 50.0, "XTest").splitlines()
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(len(x) <= 72 for x in lines))

    def test_size_includes_the_dvi_magnification(self):
        dvi = dvips.parse(DOC)
        n = named(dvi.fonts[0], mag=1.2)
        self.assertAlmostEqual(rewrite.size_px(n, dvi), 12 * 600 / 72.27)
        dvi.mag = 2000
        self.assertAlmostEqual(rewrite.size_px(n, dvi), 24 * 600 / 72.27)


class RewriteTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pfa = Path(tmp.name) / "xtest.pfa"
        self.pfa.write_bytes(CLEAR + b"deadbeef\ncleartomark\n")
        self.patches = [mock.patch.object(render, "font_map", lambda: {"xr10": "xtest.pfa"}),
                        mock.patch.object(render, "find_pfb", lambda name: self.pfa),
                        mock.patch.object(rewrite, "texps", lambda: b"%!\nTeXDict begin /rf {} def end\n")]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        self.dvi = dvips.parse(DOC)

    def test_decide(self):
        fa, fb = self.dvi.fonts
        ds = rewrite.decide(self.dvi, [named(fa), named(fb)])
        self.assertTrue(ds[0].replaced)
        self.assertEqual(ds[0].fontname, "XTest")
        self.assertFalse(ds[1].replaced)
        self.assertIn("lacks character(s) [3]", ds[1].kept)

    def test_weak_and_figure_fonts_stay_bitmaps(self):
        fa = self.dvi.fonts[0]
        self.assertIn("weak", rewrite.decide(self.dvi, [named(fa, "weak")])[0].kept)
        fa.scope = "doc1"
        self.assertIn("figure", rewrite.decide(self.dvi, [named(fa)])[0].kept)

    def test_no_type1_version(self):
        with mock.patch.object(render, "font_map", lambda: {}):
            d = rewrite.decide(self.dvi, [named(self.dvi.fonts[0])])[0]
        self.assertIn("no Type 1 version", d.kept)

    def test_rewrite(self):
        fa, fb = self.dvi.fonts
        out = rewrite.rewrite(self.dvi, rewrite.decide(self.dvi, [named(fa), named(fb)]))
        self.assertIn(b"/Fa 158[ 40 31[ 62 65[ {} 2 83.0220 /XTest rf", out)
        self.assertNotIn(b"/Fa 2 98 df", out)
        self.assertIn(b"/Fb 1 4 df", out)                           # kept
        setup = out.index(b"TeXDict begin 39158280")
        self.assertLess(out.index(b"%%BeginProcSet: texps.pro"), setup)
        self.assertLess(out.index(b"%%BeginFont: XTest"), setup)
        self.assertEqual(out.count(b"%%BeginFont"), 1)
        # Parsing the result finds only the kept bitmap font.
        self.assertEqual([f.id for f in dvips.parse(out).fonts], ["Fb"])

    def test_dvips_598_rescaling_line_goes_with_the_definition(self):
        fa = "/Fa 2 98 df" + short_char(65, b"\xff", 8, 1, 0, 1, 62) + short_char(97, b"\xf0", 4, 1, 0, 1, 40) + " E"
        doc = dvips_file("IEn S/IEn X FBB FMat/FMat[0.015 0 0 -0.015 0 0]N\n" + fa
                         + "\n/Fa load 0 Fa currentfont 66.6666666666667 scalefont put\n/FMat X/FBB X/IEn X")
        dvi = dvips.parse(doc)
        out = rewrite.rewrite(dvi, rewrite.decide(dvi, [named(dvi.fonts[0])]))
        self.assertNotIn(b"scalefont", out)
        self.assertIn(b"/XTest rf\n/FMat X/FBB X/IEn X", out)
        self.assertIn(b"FMat/FMat[0.015 0 0 -0.015 0 0]N\n/Fa 158[", out)

    def test_nothing_replaced_leaves_the_file_alone(self):
        fb = self.dvi.fonts[1]
        self.assertEqual(rewrite.rewrite(self.dvi, rewrite.decide(self.dvi, [named(fb)])), self.dvi.data)


@unittest.skipUnless(shutil.which("gs") and shutil.which("pdffonts") and shutil.which("kpsewhich"),
                     "needs Ghostscript, pdffonts and TeX Live")
class PdfTest(unittest.TestCase):
    """End to end with the installed cmr10.pfb and Ghostscript (no network)."""

    def test_pdf_uses_the_type1_font(self):
        if render.find_pfb("cmr10") is None:
            self.skipTest("cmr10.pfb not installed")
        texpro = render._kpsewhich("tex.pro")
        if texpro is None:
            self.skipTest("tex.pro not installed")
        doc = dvips_file("/Fa 1 66 df" + short_char(65, b"\xff" * 8, 8, 8, 0, 8, 62) + " E",
                         pages="Fa 100 100 a (A) show")
        # The fixture's prologue is a stub; Ghostscript needs dvips's real one.
        doc = doc.replace(b"/TeXDict 250 dict def TeXDict begin end", texpro.read_bytes())
        dvi = dvips.parse(doc)
        cmr10 = candidates.find_tfms("cmr10")[0]
        n = naming.Naming(dvi.fonts[0], "map", "sure", candidates.Candidate(cmr10, 1.0), reason="test")
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "out.pdf"
            rewrite.to_pdf(rewrite.rewrite(dvi, rewrite.decide(dvi, [n])), out)
            fonts = subprocess.run(["pdffonts", str(out)], capture_output=True, text=True).stdout
            self.assertEqual(os.listdir(d), ["out.pdf"])           # no temporary file left
        self.assertIn("CMR10", fonts)
        self.assertNotIn("Type 3", fonts)

    def test_ghostscript_errors_are_reported(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "out.pdf"
            with self.assertRaises(rewrite.RewriteError):
                rewrite.to_pdf(b"%!PS\nnosuchoperator\n", out)
            self.assertEqual(os.listdir(d), [])


class CliTest(unittest.TestCase):
    def test_default_pdf(self):
        self.assertEqual(cli.default_pdf(Path("/x/a.ps.gz")), Path("a.pdf"))
        self.assertEqual(cli.default_pdf(Path("b.PS")), Path("b.pdf"))

    def test_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            ps, pdf = Path(d) / "a.ps", Path(d) / "a.pdf"
            ps.write_bytes(DOC)
            pdf.write_bytes(b"precious")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = cli.main(["fix", str(ps), "-o", str(pdf)])
            self.assertEqual(code, cli.EXIT_ERROR)
            self.assertIn("exists", err.getvalue())
            self.assertEqual(pdf.read_bytes(), b"precious")
