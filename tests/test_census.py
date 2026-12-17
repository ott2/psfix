"""psfix census: finding the files, one row per file and per font, resuming, the summary."""
import contextlib
import gzip
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from psfix import candidates, census, cli, dvips, naming, pages, rewrite
from psfix.match import Match
from tests.fixtures import COMMENTED, TWO_FONTS, dvips_file
from tests.test_match import ROMAN

GUESSED = dvips_file(TWO_FONTS)
NAMED = dvips_file(COMMENTED, creator="dvips(k) 5.86 Copyright 1999 Radical Eye Software")
NO_BITMAPS = NAMED.replace(b"/Fa 1 66 df", b"/Xa 1 66 xx").replace(b"/Fb 1 3 df", b"/Xb 1 3 xx")


class Tree:
    """A temporary directory of files."""

    def __init__(self, test, files: dict[str, bytes]):
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name, data in files.items():
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)

    def __truediv__(self, name):
        return self.root / name


def rows(path: Path) -> list[dict[str, str]]:
    return census._read_tsv(path)


class ReaderTest(unittest.TestCase):
    def test_dvips_version(self):
        self.assertEqual(dvips.dvips_version("dvips 5.58 Copyright 1986, 1994 Radical Eye Software"), "5.58")
        self.assertEqual(dvips.dvips_version("dvipsk 5.58f Copyright 1986, 1994 Radical Eye Software"), "5.58f")
        self.assertEqual(dvips.dvips_version("dvips(k) 5.86 Copyright 1999"), "5.86")
        self.assertEqual(dvips.dvips_version("Digipaper tc2ps"), "")

    def test_kinds_of_refusal(self):
        for data, kind in ((b"not postscript", "not PostScript"), (b"%!PS\n%%Creator: x\n", "not dvips"),
                           (NO_BITMAPS, "no bitmap fonts")):
            with self.assertRaises(dvips.NotDvipsError) as cm:
                dvips.parse(data)
            self.assertEqual(cm.exception.kind, kind)
        with self.assertRaises(dvips.NotDvipsError) as cm:
            dvips.parse(NO_BITMAPS)
        self.assertIn("5.86", cm.exception.creator)

    def test_page_count(self):
        self.assertEqual(pages.count(GUESSED), 1)


class FindTest(unittest.TestCase):
    def test_suffixes_and_any_name(self):
        t = Tree(self, {"a.ps": GUESSED, "b.ps.gz": gzip.compress(NAMED), "sub/c.EPS": GUESSED,
                        "notes.txt": b"text", "report": GUESSED, "report2": gzip.compress(GUESSED),
                        "a.psfix.toml": b""})
        names = [p.name for p in census.find_files([t.root])]
        self.assertEqual(names, ["a.ps", "b.ps.gz", "c.EPS"])
        names = [p.name for p in census.find_files([t.root], any_name=True)]
        self.assertEqual(sorted(names), ["a.ps", "b.ps.gz", "c.EPS", "report", "report2"])

    def test_a_named_file_is_taken_whatever_its_name(self):
        t = Tree(self, {"report": GUESSED})
        self.assertEqual(census.find_files([t / "report", t.root]), [t / "report"])


class QuickTest(unittest.TestCase):
    def test_rows(self):
        t = Tree(self, {"guessed.ps": GUESSED, "named.ps": NAMED, "copy.ps.gz": gzip.compress(NAMED),
                        "plain.ps": b"%!PS\n%%Creator: Digipaper tc2ps\n", "type1.ps": NO_BITMAPS,
                        "junk.ps": b"\x00\x01"})
        seen = {}
        got = {p: census.census_file(t / p, quick=True, seen=seen)
               for p in ("guessed.ps", "named.ps", "copy.ps.gz", "plain.ps", "type1.ps", "junk.ps")}
        row, fonts = got["guessed.ps"]
        self.assertEqual((row.next, row.kind, row.dvips, row.dpi, row.pages, row.fonts, row.commented),
                         ("guess", "dvips", "5.58", 600, 1, 2, 0))
        self.assertEqual([(f.font, f.n, f.comment) for f in fonts], [("Fa", 3, ""), ("Fb", 1, "")])
        row, fonts = got["named.ps"]
        self.assertEqual((row.next, row.commented), ("fix", 2))
        self.assertEqual(fonts[1].comment, "cmsy10 10.95pt")
        row, _ = got["copy.ps.gz"]
        self.assertEqual((row.kind, row.next), ("duplicate", "skip"))
        self.assertIn("named.ps", row.note)
        self.assertEqual([got[p][0].kind for p in ("plain.ps", "type1.ps", "junk.ps")],
                         ["not dvips", "no bitmap fonts", "not PostScript"])
        self.assertEqual(got["type1.ps"][0].dvips, "5.86")


def decision(font, status, *, replaced=True, doubt="", kept=""):
    n = naming.Naming(font, "guess", status, candidates.Candidate(ROMAN, 1.0),
                      Match(font, [], status=status, doubt=doubt), "test")
    return rewrite.Decision(font, n, pfb=Path("x.pfb") if replaced else None, kept=kept)


class NamedTest(unittest.TestCase):
    """The naming itself is tested elsewhere; here it is replaced by fixed decisions."""

    def census(self, make):
        t = Tree(self, {"doc.ps": GUESSED})
        with mock.patch.object(naming, "name_fonts", lambda dvi, m, **kw: [d.naming for d in make(dvi)]), \
                mock.patch.object(rewrite, "decide", lambda dvi, names: make(dvi)):
            return census.census_file(t / "doc.ps")

    def test_nothing_to_look_at(self):
        made = {}

        def make(dvi):
            made.setdefault("d", [decision(dvi.fonts[0], "sure"),
                                  decision(dvi.fonts[1], "weak", doubt="variant")])
            return made["d"]
        row, fonts = self.census(make)
        self.assertEqual((row.next, row.look, row.sure, row.weak, row.replaced, row.close_calls),
                         ("fix", 0, 1, 1, 2, 1))
        self.assertEqual(fonts[1].doubt, "variant")
        self.assertEqual(fonts[1].fix, "replaced")

    def test_guess_and_kept_font_to_look_at(self):
        made = {}

        def make(dvi):
            made.setdefault("d", [decision(dvi.fonts[0], "weak", doubt="identity"),
                                  decision(dvi.fonts[1], "weak", replaced=False, kept="weak; no fit")])
            return made["d"]
        row, fonts = self.census(make)
        self.assertEqual((row.next, row.look, row.replaced), ("look", 2, 1))
        self.assertEqual(fonts[0].fix, "replaced (guess worth a look)")
        self.assertEqual(fonts[1].fix, "weak; no fit")

    def test_an_error_while_naming_is_a_row(self):
        t = Tree(self, {"doc.ps": GUESSED})
        with mock.patch.object(naming, "name_fonts", side_effect=RuntimeError("mf broke")):
            row, fonts = census.census_file(t / "doc.ps")
        self.assertEqual(row.next, "error")
        self.assertIn("mf broke", row.note)
        self.assertEqual(len(fonts), 2)


class RunTest(unittest.TestCase):
    def test_resume_writes_only_the_new_files(self):
        t = Tree(self, {"in/a.ps": GUESSED, "in/b.ps": NAMED})
        out, fonts = t / "files.tsv", t / "fonts.tsv"
        census.run([t / "in"], out=out, fonts_out=fonts, quick=True, progress=None)
        self.assertEqual([r["path"] for r in rows(out)], [str(t / "in/a.ps"), str(t / "in/b.ps")])
        (t / "in/c.ps").write_bytes(GUESSED.replace(b"test.dvi", b"other.dvi"))
        (t / "in/d.ps.gz").write_bytes(gzip.compress(GUESSED))       # a copy of a.ps
        all_rows = census.run([t / "in"], out=out, fonts_out=fonts, quick=True, resume=True, progress=None)
        self.assertEqual(len(all_rows), 4)
        got = rows(out)
        self.assertEqual([Path(r["path"]).name for r in got], ["a.ps", "b.ps", "c.ps", "d.ps.gz"])
        self.assertEqual(got[3]["kind"], "duplicate")
        self.assertEqual(out.read_text().count("path\tnext"), 1)
        self.assertEqual(len(rows(fonts)), 2 + 2 + 2)

    def test_summary(self):
        t = Tree(self, {"a.ps": GUESSED, "b.ps": NAMED, "c.ps": b"%!PS\n"})
        text = census.summary(census.run([t.root], quick=True, progress=None, stdout=io.StringIO()))
        self.assertIn("3 files: 1 guess, 1 fix, 1 skip", text)
        self.assertIn("not for psfix: 1 not dvips", text)
        self.assertIn("with 4 bitmap fonts, 2 named by dvips's comments", text)
        self.assertIn("files with most fonts to guess:\n    2  " + str(t / "a.ps"), text)

    def test_summary_of_named_files(self):
        r = {"kind": "dvips", "reversed": "", "fonts": "3", "commented": "0", "figure": "0", "sure": "2",
             "weak": "1", "none": "0", "keep": "0", "replaced": "3", "look": "1"}
        text = census.summary([{**r, "path": "x.ps", "next": "look"},
                               {**r, "path": "y.ps", "next": "look", "look": "2"}])
        self.assertIn("named (2 files): 4 sure, 2 weak, 0 none, 0 keep; fix replaces 6, 3 to look at", text)
        self.assertIn("most to look at (psfix fonts FILE for details):\n    2  y.ps\n    1  x.ps", text)


class CliTest(unittest.TestCase):
    def test_existing_output_needs_resume_or_force(self):
        t = Tree(self, {"a.ps": GUESSED, "files.tsv": b"x\n"})
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = cli.main(["census", str(t / "a.ps"), "-o", str(t / "files.tsv"), "--quick"])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("--resume", err.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["census", str(t / "a.ps"), "-o", str(t / "files.tsv"), "--quick", "--force"])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(rows(t / "files.tsv")[0]["next"], "guess")
        self.assertIn("1 files: 1 guess", out.getvalue())


if __name__ == "__main__":
    unittest.main()
