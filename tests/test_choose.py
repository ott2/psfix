"""The kinds of doubt (shape.doubt) and the default action for weak fonts (naming.choose)."""
import unittest
from dataclasses import replace
from unittest import mock

from psfix import candidates, naming, shape
from psfix.bitmap import Image
from psfix.match import Match, Scored
from tests.test_match import ROMAN, SANS, SLANTED, font_from, tfm, WIDTHS_A

EXOTIC = replace(tfm("xdv10", 10.0, WIDTHS_A), extended=True)     # only in the extended set
FONT = font_from(ROMAN, codes=[65, 66])


def scored(t, total_shape, fit, mag=1.0, rendered=True):
    return Scored(candidates.Candidate(t, mag), 0.0, 0.0, 2, 0, shape_cost=total_shape,
                  rendered=rendered, fit=fit)


def weak(*ranked, alike=()):
    return naming.Naming(FONT, "guess", "weak", ranked[0].cand,
                         Match(FONT, list(ranked), status="weak", alike=list(alike)), "close")


def sure(*ranked, alike=()):
    return naming.Naming(FONT, "guess", "sure", ranked[0].cand,
                         Match(FONT, list(ranked), status="sure", alike=list(alike)), "margin")


class ChooseTest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(naming, "has_type1", lambda name: True)   # the test TFMs
        p.start()
        self.addCleanup(p.stop)

    def test_a_common_best_that_draws_the_characters_is_used(self):
        n = naming.choose([weak(scored(ROMAN, 1.0, 0.10), scored(SANS, 2.0, 0.12))])[0]
        self.assertTrue(n.accepted and n.substitute)
        self.assertEqual(n.cand.name, "xr10")

    def test_a_common_font_nearly_as_good_beats_an_unusual_best(self):
        n = naming.choose([weak(scored(EXOTIC, 1.0, 0.05), scored(SANS, 9.5, 0.12))])[0]
        self.assertTrue(n.accepted)
        self.assertEqual(n.cand.name, "xss10")
        self.assertIn("common font", n.choice)

    def test_only_unusual_fonts_fit(self):
        # The common rival is beyond the margin, or draws other characters.
        far = naming.choose([weak(scored(EXOTIC, 1.0, 0.05), scored(SANS, 12.0, 0.12))])[0]
        poor = naming.choose([weak(scored(EXOTIC, 1.0, 0.05), scored(SANS, 9.0, 0.40))])[0]
        for n in (far, poor):
            self.assertFalse(n.substitute)
            self.assertIn("only unusual fonts fit", n.choice)

    def test_an_unusual_family_the_document_uses_is_common(self):
        other = font_from(SLANTED, codes=[65], fid="Fb")
        used = naming.Naming(other, "guess", "sure", candidates.Candidate(EXOTIC, 1.0), None, "margin")
        n = naming.choose([used, weak(scored(EXOTIC, 1.0, 0.05), scored(SANS, 9.5, 0.12))])[1]
        self.assertEqual((n.accepted, n.cand.name), (True, "xdv10"))

    def test_no_shapes_fit(self):
        n = naming.choose([weak(scored(ROMAN, 1.0, 0.40), scored(SANS, 2.0, 0.45))])[0]
        self.assertFalse(n.substitute)
        self.assertIn("no candidate's shapes fit", n.choice)

    def test_undrawn_best_is_kept(self):
        n = naming.choose([weak(scored(ROMAN, 1.0, None, rendered=False))])[0]
        self.assertFalse(n.substitute)

    def test_flags(self):
        poor = weak(scored(ROMAN, 1.0, 0.40), scored(SANS, 2.0, 0.45))
        self.assertTrue(naming.choose([poor], accept_weak=True)[0].substitute)
        good = weak(scored(ROMAN, 1.0, 0.10), scored(SANS, 2.0, 0.12))
        self.assertFalse(naming.choose([good], sure_only=True)[0].substitute)

    def test_sure_unusual_font_takes_a_common_lookalike(self):
        n = naming.choose([sure(scored(EXOTIC, 1.0, 0.05), alike=[scored(ROMAN, 1.2, 0.05)])])[0]
        self.assertEqual((n.status, n.cand.name), ("sure", "xr10"))
        self.assertIn("a common font", n.reason)


A = Image.from_text("##..\n##..\n####")
A2 = Image.from_text("##..\n###.\n####")     # one pixel off A
STAR = Image.from_text("#.#.\n.#..\n#.#.")


class DoubtTest(unittest.TestCase):
    def doubt(self, best_img, rival_img, names=lambda name: None):
        best, rival = scored(ROMAN, 1.0, None), scored(SANS, 2.0, None)
        orig = {65: A}
        images = {str(best.cand): {65: best_img}, str(rival.cand): {65: rival_img}}
        best = replace(best, fit=shape.mean_ratio(orig, images[str(best.cand)]))
        return shape.doubt(Match(FONT, [best, rival]), orig, images, names)

    def test_variant(self):
        kind, why = self.doubt(A, A2)
        self.assertEqual(kind, "variant")
        self.assertIn("draws them alike", why)

    def test_identity_by_shape(self):
        self.assertEqual(self.doubt(A, STAR)[0], "identity")

    def test_identity_by_glyph_names(self):
        names = {"xr10": {65: "one"}, "xss10": {65: "asteriskmath"}}
        kind, why = self.doubt(A, STAR, names.get)
        self.assertEqual(kind, "identity")
        self.assertIn("one/asteriskmath", why)

    def test_poor_fit_is_not_a_variant(self):
        self.assertEqual(self.doubt(STAR, STAR)[0], "identity")


if __name__ == "__main__":
    unittest.main()
