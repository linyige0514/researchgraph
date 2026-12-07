"""Adapter tests: live calls, labeled fallback, and the config switch."""
import os
import re
import unittest
from pathlib import Path
from unittest import mock

from queries.entities import get_author_details as member2_get_author_details

from app import data_source

APP_DIR = Path(__file__).resolve().parents[1] / "app"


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

    def test_semantic_model_error_is_not_replaced_with_sample_scores(self):
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "auto"}):
            with mock.patch.object(data_source, "database_reachable", return_value=True):
                with mock.patch.object(data_source, "semantic_search_live",
                                       side_effect=RuntimeError("model unavailable")):
                    with self.assertRaises(data_source.DataSourceError) as caught:
                        data_source.semantic_search("citation graphs")
        self.assertIn("model unavailable", str(caught.exception))
        self.assertNotIn("MOCK DATA", str(caught.exception))

    def test_minilm_semantic_search_calls_member2(self):
        payload = [{"paper_id": "W100", "score": 0.9}]
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "live"}):
            with mock.patch.object(data_source, "database_reachable", return_value=True):
                with mock.patch.object(data_source, "semantic_search_live", return_value=payload) as live:
                    result = data_source.semantic_search("citation graphs", limit=5)
        live.assert_called_once_with("citation graphs", limit=5)
        self.assertEqual(result.source, "live")
        self.assertEqual(result.data, payload)

    def test_openai_corpus_is_rejected_before_local_search(self):
        config = {"embedding": {"provider": "openai", "model": "text-embedding-3-small", "dimension": 1536}}
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "live"}):
            with mock.patch.object(data_source, "load_config", return_value=config):
                with mock.patch.object(data_source, "semantic_search_live") as live:
                    with self.assertRaises(data_source.DataSourceError):
                        data_source.semantic_search("citation graphs")
        live.assert_not_called()

    def test_mock_semantic_search_still_uses_the_sample(self):
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "mock"}):
            with mock.patch.object(data_source, "semantic_search_live",
                                   side_effect=AssertionError("live semantic search")):
                result = data_source.semantic_search("citation graphs")
        self.assertEqual(result.label, "MOCK DATA")
        self.assertEqual(result.data[0]["paper_id"], "W100")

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


class EnvOnlySwitchTest(unittest.TestCase):
    """Sample vs ArangoDB is selected by environment variables, not a code edit."""

    def setUp(self):
        data_source.clear_probe_cache()

    def tearDown(self):
        data_source.clear_probe_cache()
        from shared.db import get_read_db
        get_read_db.cache_clear()

    def test_same_call_switches_when_only_the_env_changes(self):
        live_rows = [{"paper_id": "W9", "title": "From the shared database", "doi": None,
                      "openalex_id": "https://openalex.org/W9", "publication_year": 2024}]
        with mock.patch.object(data_source, "database_reachable", return_value=True):
            with mock.patch.object(data_source, "search_papers_live", return_value=live_rows) as live:
                with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "mock"}):
                    sample = data_source.search_papers("graph")
                self.assertEqual(live.call_count, 0)
                with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "live"}):
                    real = data_source.search_papers("graph")
        live.assert_called_once_with("graph", limit=20)
        self.assertEqual(sample.label, "MOCK DATA")
        self.assertEqual(sample.data[0]["paper_id"], "W100")
        self.assertEqual(real.source, "live")
        self.assertEqual(real.label, "")
        self.assertEqual(real.data, live_rows)

    def test_author_lookup_calls_member2_function(self):
        self.assertIs(data_source.get_author_details_live, member2_get_author_details)
        profile = {"author_id": "A9", "display_name": "From the database",
                   "openalex_id": "https://openalex.org/A9", "orcid": None}
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "live"}):
            with mock.patch.object(data_source, "database_reachable", return_value=True):
                with mock.patch.object(data_source, "get_author_details_live",
                                       return_value=profile) as live:
                    result = data_source.get_author_details("A9")
        live.assert_called_once_with("A9")
        self.assertEqual(result.source, "live")
        self.assertEqual(result.data, profile)
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "mock"}):
            sample = data_source.get_author_details("A1")
        self.assertEqual(sample.label, "MOCK DATA")
        self.assertEqual(sample.data["display_name"], "Ada Lovelace")
        self.assertNotIn("abstract_text", sample.data)

    def test_reachability_probe_uses_arango_url(self):
        data_source.clear_probe_cache()
        with mock.patch.dict(os.environ, {"ARANGO_URL": "http://db.example.edu:8529"}):
            with mock.patch("app.data_source.socket.create_connection",
                            return_value=mock.MagicMock()) as conn:
                self.assertTrue(data_source.database_reachable())
        conn.assert_called_once_with(("db.example.edu", 8529), timeout=1.5)

    def test_read_only_client_uses_arango_env(self):
        from shared.db import get_read_db
        get_read_db.cache_clear()
        with mock.patch.dict(os.environ, {
            "ARANGO_URL": "http://shared.example:8529",
            "ARANGO_DB": "team_corpus",
            "ARANGO_APP_USER": "researchgraph_app",
            "ARANGO_APP_PASSWORD": "not-a-real-password",
        }):
            with mock.patch("arango.ArangoClient") as client:
                client.return_value.db.return_value = object()
                get_read_db()
        client.assert_called_once_with(hosts="http://shared.example:8529")
        client.return_value.db.assert_called_once_with(
            "team_corpus", username="researchgraph_app", password="not-a-real-password")

    def test_app_source_does_not_hardcode_a_host_or_key(self):
        key_literal = re.compile(r"""OPENAI_API_KEY\s*=\s*['"][^'"]+['"]""")
        host_literal = re.compile(r"""ARANGO_URL\s*=\s*['"]http""")
        secret = re.compile(r"sk-[A-Za-z0-9]{8,}")
        offenders = []
        for path in APP_DIR.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            if key_literal.search(text) or host_literal.search(text) or secret.search(text):
                offenders.append(path.name)
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
