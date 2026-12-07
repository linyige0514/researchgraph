"""Offline checks for the labeled sample corpus (Member 4). No database."""
import unittest

from app import mock_data


class SearchAndDetailsTest(unittest.TestCase):
    def test_title_search_is_case_insensitive_and_core_only(self):
        rows = mock_data.search_papers("  GRAPH ")
        self.assertEqual([row["paper_id"] for row in rows], ["W100"])
        self.assertEqual(rows[0]["doi"], "https://doi.org/10.1/abc")
        self.assertEqual(rows[0]["openalex_id"], "https://openalex.org/W100")

    def test_empty_keyword_returns_nothing(self):
        self.assertEqual(mock_data.search_papers("   "), [])

    def test_stub_is_not_searchable(self):
        self.assertEqual(mock_data.search_papers("W999"), [])

    def test_limit_is_capped_at_20(self):
        rows = mock_data.search_papers("e", limit=100)
        self.assertLessEqual(len(rows), 20)
        self.assertGreaterEqual(len(rows), 1)

    def test_paper_details_match_member2_shape(self):
        paper = mock_data.get_paper_details("W100")
        self.assertEqual(paper["abstract_text"], "We study graphs and citations")
        self.assertIsNone(mock_data.get_paper_details("https://openalex.org/W100"))
        self.assertIsNone(mock_data.get_paper_details("W123456"))

    def test_trends(self):
        self.assertEqual(mock_data.get_publication_trends(),
                         [{"year": 2021, "count": 2}, {"year": 2022, "count": 1}])


class EntityTest(unittest.TestCase):
    def test_author_lookup_is_separate_from_paper_details(self):
        """Paper details stay Member 2's shape. Authors are a second lookup."""
        paper = mock_data.get_paper_details("W100")
        self.assertEqual(set(paper), {
            "paper_id", "openalex_id", "title", "publication_year", "doi", "abstract_text"})
        self.assertNotIn("author", paper)
        author = mock_data.get_author_details("A1")
        self.assertEqual(author["display_name"], "Ada Lovelace")
        self.assertEqual(author["openalex_id"], "https://openalex.org/A1")
        # Member 2 matches the short key, not the full OpenAlex URL.
        self.assertIsNone(mock_data.get_author_details("https://openalex.org/A1"))
        collabs = mock_data.find_collaborators("A1")
        self.assertEqual(collabs["author"]["author_id"], "A1")
        self.assertEqual(collabs["collaborators"][0]["author_id"], "A2")

    def test_author_and_institution_profiles(self):
        author = mock_data.get_author_details("A2")
        self.assertEqual(author["display_name"], "Alan Turing")
        self.assertEqual(author["orcid"], "https://orcid.org/0000-0001")
        self.assertIsNone(mock_data.get_author_details("A424242"))
        inst = mock_data.get_institution_details("I10")
        self.assertEqual(inst["display_name"], "Northeastern University")
        self.assertEqual(inst["openalex_id"], "https://openalex.org/I10")
        self.assertIsNone(mock_data.get_institution_details("nope"))


class SemanticSampleTest(unittest.TestCase):
    def test_overlap_ranks_sample_text_without_embeddings(self):
        self.assertEqual(mock_data.semantic_search("  "), [])
        rows = mock_data.semantic_search("citation graphs")
        self.assertEqual(rows[0]["paper_id"], "W100")
        self.assertGreater(rows[0]["score"], 0)
        self.assertNotIn("W999", {row["paper_id"] for row in rows})


class CitationSampleTest(unittest.TestCase):
    def test_references_depth_2_hides_stub_in_core_scope(self):
        result = mock_data.explore_citations("W400", depth=2, direction="references")
        depth = {node["id"]: node["depth"] for node in result["nodes"]}
        self.assertEqual(depth, {"W400": 0, "W100": 1, "W200": 2})
        self.assertIn(("W100", "W200"), {(e["source"], e["target"]) for e in result["edges"]})
        self.assertNotIn("W999", depth)
        self.assertTrue(any("non-core" in note for note in result["notices"]))

    def test_all_scope_keeps_stub_and_doi(self):
        result = mock_data.explore_citations(
            "https://openalex.org/W400", depth=1, direction="references", scope="all")
        self.assertEqual(result["paper_id"], "W400")
        ids = {node["id"] for node in result["nodes"]}
        self.assertEqual(ids, {"W400", "W100", "W999"})
        w100 = next(node for node in result["nodes"] if node["id"] == "W100")
        self.assertEqual(w100["doi"], "https://doi.org/10.1/abc")
        stub = next(node for node in result["nodes"] if node["id"] == "W999")
        self.assertTrue(stub["is_stub"])

    def test_cited_by_edge_points_at_the_cited_paper(self):
        result = mock_data.explore_citations("W100", depth=1, direction="cited_by")
        self.assertEqual([(e["source"], e["target"]) for e in result["edges"]], [("W400", "W100")])

    def test_depth_cap_unknown_id_and_bad_direction(self):
        capped = mock_data.explore_citations("W400", depth=5)
        self.assertEqual(capped["depth"], 2)
        self.assertTrue(any("capped" in note for note in capped["notices"]))
        self.assertFalse(mock_data.explore_citations("W123456")["found"])
        self.assertFalse(mock_data.explore_citations("A1")["found"])
        with self.assertRaises(ValueError):
            mock_data.explore_citations("W100", direction="sideways")

    def test_no_outgoing_citations_notice(self):
        result = mock_data.explore_citations("W200", depth=1, direction="references")
        self.assertEqual(result["edges"], [])
        self.assertTrue(any("No citations found" in note for note in result["notices"]))


class CollaboratorAndInstitutionSampleTest(unittest.TestCase):
    def test_shared_papers_are_distinct(self):
        result = mock_data.find_collaborators("A1")
        self.assertEqual(result["core_paper_count"], 2)
        self.assertEqual([(c["author_id"], c["shared_paper_count"]) for c in result["collaborators"]],
                         [("A2", 1)])
        self.assertEqual(result["collaborators"][0]["example_paper_ids"], ["W100"])
        self.assertEqual(result["collaborators"][0]["openalex_id"], "https://openalex.org/A2")

    def test_unknown_author(self):
        self.assertIsNone(mock_data.find_collaborators("W100")["author"])
        missing = mock_data.find_collaborators("A424242")
        self.assertIsNone(missing["author"])
        self.assertTrue(missing["notices"])

    def test_institution_counts_use_distinct_papers(self):
        top = mock_data.get_top_institutions()
        i10 = next(row for row in top if row["institution_id"] == "I10")
        self.assertEqual(i10["paper_count"], 2)
        self.assertEqual(i10["author_count"], 2)
        self.assertEqual(mock_data.get_institution_paper_count("I10", year_from=2022)["paper_count"], 1)
        self.assertEqual(mock_data.get_institution_paper_count("I20")["paper_count"], 1)
        self.assertIsNone(mock_data.get_institution_paper_count("not-an-id"))


if __name__ == "__main__":
    unittest.main()
