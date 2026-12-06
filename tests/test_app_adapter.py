"""Adapter tests: live calls, labeled fallback, and the config switch."""
import os
import unittest
from unittest import mock

from app import data_source


class ModeTest(unittest.TestCase):
    def test_env_overrides_config(self):
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "mock"}):
            self.assertEqual(data_source.get_mode(), "mock")
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": ""}):
            with mock.patch.object(data_source, "load_config",
                                   return_value={"app": {"data_source": "live"}}):
                self.assertEqual(data_source.get_mode(), "live")

    def test_unknown_values_fall_back_to_auto(self):
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "banana"}):
            with mock.patch.object(data_source, "load_config",
                                   return_value={"app": {"data_source": "sometimes"}}):
                self.assertEqual(data_source.get_mode(), "auto")


class FallbackTest(unittest.TestCase):
    def setUp(self):
        data_source.clear_probe_cache()

    def test_mock_mode_does_not_call_live_or_probe(self):
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "mock"}):
            with mock.patch.object(data_source, "search_papers_live",
                                   side_effect=AssertionError("live search")):
                with mock.patch.object(data_source, "database_reachable",
                                       side_effect=AssertionError("probe")):
                    result = data_source.search_papers("graph")
        self.assertTrue(result.is_mock)
        self.assertEqual(result.label, "MOCK DATA")
        self.assertEqual(result.data[0]["paper_id"], "W100")
        self.assertIsNone(result.error)

    def test_empty_live_result_is_not_replaced(self):
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "auto"}):
            with mock.patch.object(data_source, "database_reachable", return_value=True):
                with mock.patch.object(data_source, "search_papers_live", return_value=[]):
                    result = data_source.search_papers("zzzz-not-a-title")
        self.assertEqual(result.source, "live")
        self.assertEqual(result.data, [])
        self.assertEqual(result.label, "")

    def test_auto_uses_sample_when_database_is_down(self):
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "auto"}):
            with mock.patch.object(data_source, "database_reachable", return_value=False):
                with mock.patch.object(data_source, "get_publication_trends_live",
                                       side_effect=AssertionError("should not query")):
                    result = data_source.get_publication_trends()
        self.assertEqual(result.label, "MOCK DATA")
        self.assertEqual(result.data, [{"year": 2021, "count": 2}, {"year": 2022, "count": 1}])
        self.assertIn("not reachable", result.error)

    def test_live_mode_raises_when_database_is_down(self):
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "live"}):
            with mock.patch.object(data_source, "database_reachable", return_value=False):
                with self.assertRaises(data_source.DataSourceError) as caught:
                    data_source.get_paper_details("W100")
        self.assertIn("RESEARCHGRAPH_DATA_SOURCE=mock", str(caught.exception))

    def test_auto_falls_back_on_arango_errors_only(self):
        class FakeArangoError(Exception):
            pass
        FakeArangoError.__module__ = "arango.exceptions"

        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "auto"}):
            with mock.patch.object(data_source, "database_reachable", return_value=True):
                with mock.patch.object(data_source, "get_author_details_live",
                                       side_effect=FakeArangoError("auth failed")):
                    result = data_source.get_author_details("A1")
        self.assertTrue(result.is_mock)
        self.assertEqual(result.data["display_name"], "Ada Lovelace")
        self.assertIn("FakeArangoError", result.error)

    def test_semantic_api_error_is_not_replaced_with_sample_scores(self):
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "auto"}):
            with mock.patch.object(data_source, "database_reachable", return_value=True):
                with mock.patch.object(data_source, "semantic_search_live",
                                       side_effect=RuntimeError("openai auth")):
                    with self.assertRaises(data_source.DataSourceError) as caught:
                        data_source.semantic_search("citation graphs")
        self.assertIn("openai auth", str(caught.exception))

    def test_bad_citation_direction_is_rejected_before_fallback(self):
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "mock"}):
            with self.assertRaises(ValueError):
                data_source.explore_citations("W100", direction="sideways")

    def test_live_success_returns_teammate_payload(self):
        payload = [{"paper_id": "W1", "title": "From the database", "doi": "https://doi.org/10.1/live",
                    "openalex_id": "https://openalex.org/W1", "publication_year": 2024}]
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "live"}):
            with mock.patch.object(data_source, "database_reachable", return_value=True):
                with mock.patch.object(data_source, "search_papers_live", return_value=payload) as live:
                    result = data_source.search_papers("database", limit=5)
        live.assert_called_once_with("database", limit=5)
        self.assertEqual(result.source, "live")
        self.assertEqual(result.data, payload)


if __name__ == "__main__":
    unittest.main()
