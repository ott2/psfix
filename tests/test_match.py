import math
import unittest

from psfix import candidates, match
from psfix.dvips import BitmapFont, Glyph
from psfix.tfm import TFM

DPI = 600


def tfm(name, design, widths, height=0.7, depth=0.0):
    """A TFM with the given widths (design-size units) and one height and depth."""
    return TFM(name=name, checksum=0, design_size=design, widths=dict(widths),
               heights={c: height for c in widths}, depths={c: depth for c in widths})


def font_from(t: TFM, mag: float = 1.0, codes=None, dvi_mag=1000, fid="Fa", bump=()):
    """A bitmap font as dvips would write it for ``t`` at ``mag``; codes in
    ``bump`` get an escapement one pixel too wide."""
    ppu = match.pk_resolution(DPI, dvi_mag, mag) / 72.27 * t.design_size
    glyphs = {}
    for c in codes if codes is not None else t.widths:
        top = math.floor(t.heights[c] * ppu + 0.5)
        bottom = math.floor(t.depths[c] * ppu + 0.5)
        dx = math.floor(t.widths[c] * ppu + 0.5) + (c in bump)
        glyphs[c] = Glyph(code=c, width=5, height=top + bottom, hoff=0, voff=top, dx=dx, bitmap=b"")
    return BitmapFont(id=fid, nchars=len(glyphs), maxcode=max(glyphs), glyphs=glyphs, span=(0, 0))


WIDTHS_A = {c: 0.3 + 0.017 * (c % 23) for c in range(65, 91)}
WIDTHS_B = {c: 0.32 + 0.011 * (c % 19) for c in range(65, 91)}
ROMAN = tfm("xr10", 10.0, WIDTHS_A)
SLANTED = tfm("xsl10", 10.0, WIDTHS_A)            # a metric twin of ROMAN
SANS = tfm("xss10", 10.0, WIDTHS_B)
ROMAN12 = tfm("xr12", 12.0, {c: w * 0.97 for c, w in WIDTHS_A.items()})
# xr9 at \magstephalf (9.855pt) has exactly xr10's escapements and ink.
ROMAN9 = tfm("xr9", 9.0, {c: w * 10 / 9.855 for c, w in WIDTHS_A.items()}, height=0.7 * 10 / 9.855)


class MatchTest(unittest.TestCase):
    def test_true_font_is_sure(self):
        m = match.match_font(font_from(ROMAN), [ROMAN, SANS, ROMAN12], DPI)
        self.assertEqual(str(m.best.cand), "xr10 @ 1X")
        self.assertEqual(m.status, "sure")
        self.assertEqual(m.best.dx_exact, 26)

    def test_magstep(self):
        m = match.match_font(font_from(ROMAN, 1.2), [ROMAN, SANS], DPI)
        self.assertEqual(str(m.best.cand), "xr10 @ 1.2X")
        self.assertEqual(m.status, "sure")

    def test_dvi_magnification(self):
        f = font_from(SANS, 1.0, dvi_mag=1200)
        m = match.match_font(f, [ROMAN, SANS], DPI, dvi_mag=1200)
        self.assertEqual(str(m.best.cand), "xss10 @ 1X")

    def test_metric_twins_are_never_sure(self):
        m = match.match_font(font_from(ROMAN), [ROMAN, SLANTED, SANS], DPI)
        self.assertEqual(m.status, "weak")
        self.assertEqual(m.margin, 0.0)
        self.assertEqual({s.cand.name for s in m.tied()}, {"xr10", "xsl10"})

    def test_deterministic_order(self):
        a = match.match_font(font_from(ROMAN), [ROMAN, SLANTED], DPI)
        b = match.match_font(font_from(ROMAN), [SLANTED, ROMAN], DPI)
        self.assertEqual([str(s.cand) for s in a.ranked], [str(s.cand) for s in b.ranked])

    def test_one_odd_glyph_is_tolerated(self):
        m = match.match_font(font_from(ROMAN, bump={70}), [ROMAN, SANS], DPI)
        self.assertEqual(str(m.best.cand), "xr10 @ 1X")
        self.assertEqual(m.status, "sure")
        self.assertEqual(m.best.dx_exact, 25)

    def test_many_odd_glyphs_are_not_sure(self):
        m = match.match_font(font_from(ROMAN, bump=set(range(65, 75))), [ROMAN], DPI)
        self.assertEqual(m.status, "weak")

    def test_missing_character_rules_a_candidate_out(self):
        small = tfm("xsmall", 10.0, {c: w for c, w in WIDTHS_A.items() if c < 80})
        m = match.match_font(font_from(ROMAN), [small, ROMAN], DPI)
        self.assertNotIn("xsmall", {s.cand.name for s in m.ranked})

    def test_odd_size_is_found_but_weak(self):
        m = match.match_font(font_from(SANS, 1.037), [SANS, ROMAN], DPI)
        self.assertEqual(m.best.cand.name, "xss10")
        self.assertAlmostEqual(m.best.cand.mag, 1.037, places=2)
        self.assertEqual(m.status, "weak")

    def test_nothing_fits(self):
        f = font_from(ROMAN)
        wide = tfm("xwide", 10.0, {c: 0.9 - 0.02 * (c % 13) for c in WIDTHS_A})
        m = match.match_font(f, [wide], DPI, mags=(1.0,))
        self.assertEqual(m.status, "none")

    def test_no_candidate(self):
        m = match.match_font(font_from(ROMAN), [], DPI)
        self.assertEqual(m.status, "none")
        self.assertIsNone(m.best)


class CandidateTest(unittest.TestCase):
    def test_priors(self):
        self.assertLess(candidates.mag_prior(1.0), candidates.mag_prior(1.2))
        self.assertLess(candidates.mag_prior(1.2), candidates.mag_prior(1.1))
        self.assertLess(candidates.mag_prior(1.1), candidates.mag_prior(1.037))

    def test_pk_resolution(self):
        self.assertEqual(match.pk_resolution(600, 1000, 1.095), 657)
        self.assertEqual(match.pk_resolution(600, 1000, 1.728), 1037)
        self.assertEqual(match.pk_resolution(300, 1200, 1.0), 360)

    def test_same_shape(self):
        a = candidates.Candidate(ROMAN, 1.095)
        self.assertTrue(match.same_shape(a, candidates.Candidate(ROMAN, 1.1)))
        self.assertFalse(match.same_shape(a, candidates.Candidate(ROMAN, 1.2)))
        self.assertFalse(match.same_shape(a, candidates.Candidate(SLANTED, 1.095)))


class ContextTest(unittest.TestCase):
    """The prior for sizes the document's sure fonts use (PRIOR_OFF_CONTEXT)."""

    def test_in_context(self):
        self.assertTrue(candidates.in_context(10.95, (10.9545,)))
        self.assertFalse(candidates.in_context(9.855, (10.0, 7.0)))
        self.assertTrue(candidates.in_context(9.855, ()))      # nothing known: no penalty

    def test_family(self):
        self.assertEqual([candidates.family_of(n) for n in ("cmbsy10", "ecrb0600", "md-chb7v", "line10")],
                         ["cmbsy", "ecrb", "md-chb", "line"])
        ctx = candidates.Context((10.0,), frozenset({"cmr", "cmsy"}))
        self.assertFalse(ctx.off_family("cmsy6"))
        self.assertTrue(ctx.off_family("cmbsy5"))
        self.assertFalse(candidates.Context().off_family("cmbsy5"))

    def test_a_family_the_document_uses_wins_a_tie(self):
        m = match.match_font(font_from(ROMAN), [ROMAN, SLANTED], DPI)
        self.assertEqual(m.status, "weak")
        m = match.match_font(font_from(ROMAN), [ROMAN, SLANTED], DPI,
                             context=candidates.Context((10.0,), frozenset({"xsl"})))
        self.assertEqual((str(m.best.cand), m.status), ("xsl10 @ 1X", "weak"))   # 2 nats: not sure alone

    def test_neighbouring_size_is_weak_without_context(self):
        m = match.match_font(font_from(ROMAN, codes=[65]), [ROMAN, ROMAN9], DPI)
        self.assertEqual((str(m.best.cand), m.status), ("xr10 @ 1X", "weak"))
        self.assertEqual(str(m.rival.cand), "xr9 @ 1.095X")

    def test_the_documents_sizes_settle_it(self):
        m = match.match_font(font_from(ROMAN, codes=[65]), [ROMAN, ROMAN9], DPI,
                             context=candidates.Context((7.0, 10.0)))
        self.assertEqual((str(m.best.cand), m.status), ("xr10 @ 1X", "sure"))
        m = match.match_font(font_from(ROMAN, codes=[65]), [ROMAN, ROMAN9], DPI,
                             context=candidates.Context((9.855,)))
        self.assertEqual(str(m.best.cand), "xr9 @ 1.095X")


if __name__ == "__main__":
    unittest.main()
