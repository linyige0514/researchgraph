"""SVG graph drawings stay free of raw markup from paper titles."""
import unittest

from app.network import citation_svg, coauthor_svg


class NetworkSvgTest(unittest.TestCase):
    def test_citation_layout_draws_edges_and_escapes_titles(self):
        svg = citation_svg(
            [
                {"id": "W400", "title": "Diffusion", "depth": 0, "is_core": True, "is_stub": False},
                {"id": "W100", "title": "<script>alert(1)</script>", "depth": 1,
                 "is_core": True, "is_stub": False},
            ],
            [{"source": "W400", "target": "W100", "type": "CITES"}],
        )
        self.assertIn("W400", svg)
        self.assertIn("W100", svg)
        self.assertIn("<line ", svg)
        self.assertNotIn("<script>", svg)
        self.assertIn("&lt;script&gt;", svg)

    def test_coauthor_svg_uses_shared_counts(self):
        svg = coauthor_svg(
            {"author_id": "A1", "display_name": "Ada Lovelace"},
            [{"author_id": "A2", "display_name": "Alan Turing", "shared_paper_count": 3}],
        )
        self.assertIn("A1", svg)
        self.assertIn("A2", svg)
        self.assertIn("3 shared", svg)

    def test_empty_inputs(self):
        self.assertEqual(citation_svg([], []), "")
        self.assertEqual(coauthor_svg(None, []), "")


if __name__ == "__main__":
    unittest.main()
