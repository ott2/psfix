import unittest
from unittest import mock

from psfix import explain
from psfix.candidates import Candidate
from psfix.dvips import BitmapFont, FontComment
from psfix.naming import Naming
from tests.test_match import ROMAN


def naming(reason="", cand=None, status="sure", comment=None, missing=""):
    font = BitmapFont("Fa", 1, 65, {}, (0, 0), comment=comment)
    return Naming(font, "guess", status, cand, reason=reason, missing=missing)


class ExplainTest(unittest.TestCase):
    def test_table_is_well_formed(self):
        t = explain.table()
        self.assertGreater(len(t["font"]), 5)
        for entry in t["font"]:
            self.assertTrue(entry["match"] and entry["note"])
        self.assertEqual(set(t["situation"]),
                         {"zero-escapements", "escapements-fit-nothing", "no-type1", "not-installed"})

    def test_font_notes(self):
        self.assertIn("Blackboard bold", explain.font_note("bbm10"))
        self.assertIn("Chess", explain.font_note("chess20"))
        self.assertIsNone(explain.font_note("cmr10"))

    @mock.patch.object(explain, "has_type1", lambda name: name != "xr10")
    def test_situations(self):
        sit = explain.table()["situation"]
        cand = Candidate(ROMAN, 1.0)
        self.assertEqual(explain.notes(naming("named by shape alone: every escapement is 0 (...)")),
                         [sit["zero-escapements"]])
        self.assertIn(sit["no-type1"], explain.notes(naming(cand=cand)))
        self.assertEqual(explain.notes(naming(cand=cand, status="none")), [])
        n = naming(comment=FontComment("tamil8", 8.0, 1), missing="tamil8")
        notes = explain.notes(n)
        self.assertIn("Tamil", notes[0])
        self.assertEqual(notes[1], sit["not-installed"])


if __name__ == "__main__":
    unittest.main()
