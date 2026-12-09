import re
import unittest

from psfix import pages

# dvips -r: three pages, last first; the middle one embeds a figure with a
# %%Page: line of its own, which is not a page of the document.
REVERSED = b"""%!PS-Adobe-2.0
%%Creator: dvips 5.60 Copyright 1986, 1996 Radical Eye Software
%%Pages: 3 -1
%%PageOrder: Descend
%%EndComments
TeXDict begin 39158280 55380996 1000 300 300 (test.dvi) @start
end
%%EndProlog
%%BeginSetup
TeXDict begin
%%EndSetup
%%Page: 3 1
3 2 bop (three) eop
%%Page: 2 2
2 1 bop
%%BeginDocument: fig.eps
%%Page: 1 1
(figure) show
%%EndDocument
(two) eop
%%Page: 1 3
1 0 bop (one) eop
%%Trailer
end
%%EOF
"""


class OrderTest(unittest.TestCase):
    def test_signal_is_the_order_in_pages(self):
        self.assertTrue(pages.reversed_order(REVERSED))
        # dvips 5.60 wrote Descend into files whose pages ascend: not enough.
        self.assertFalse(pages.reversed_order(REVERSED.replace(b"%%Pages: 3 -1", b"%%Pages: 3 0")))
        self.assertFalse(pages.reversed_order(REVERSED.replace(b"%%Pages: 3 -1", b"%%Pages: 3")))

    def test_ascending(self):
        out = pages.ascending(REVERSED)
        self.assertLess(out.index(b"(one)"), out.index(b"(two)"))
        self.assertLess(out.index(b"(two)"), out.index(b"(three)"))
        self.assertEqual(re.findall(rb"^%%Page: \S+ \d+", out, re.M),
                         [b"%%Page: 1 1", b"%%Page: 2 2", b"%%Page: 1 1", b"%%Page: 3 3"])
        self.assertIn(b"%%Pages: 3\n%%PageOrder: Ascend\n", out)
        self.assertFalse(pages.reversed_order(out))
        self.assertTrue(out.endswith(b"(three) eop\n%%Trailer\nend\n%%EOF\n"))
        self.assertEqual(sorted(out.splitlines()), sorted(
            REVERSED.replace(b"%%Pages: 3 -1", b"%%Pages: 3").replace(b"Descend", b"Ascend")
            .replace(b"%%Page: 3 1", b"%%Page: 3 3").replace(b"%%Page: 1 3", b"%%Page: 1 1")
            .splitlines()))

    def test_sections_are_left_alone(self):
        doc = REVERSED.replace(b"%%EndSetup\n", b"%%EndSetup\n%DVIPSBeginSection\n")
        doc = doc.replace(b"%%Page: 1 3\n", b"%DVIPSBeginSection\n%%Page: 1 3\n")
        with self.assertRaises(pages.OrderError):
            pages.ascending(doc)


if __name__ == "__main__":
    unittest.main()
