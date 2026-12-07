"""Approved-tool wrapper, mock marking, and grounded assistant replies."""
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from graph import tools as graph_tools

from app import assistant, tools


class _ToolMessage(SimpleNamespace):
    type = "tool"


class _AIMessage(SimpleNamespace):
    type = "ai"


class ApprovedToolsTest(unittest.TestCase):
    def setUp(self):
        self._env = os.environ.get("RESEARCHGRAPH_DATA_SOURCE")
        os.environ["RESEARCHGRAPH_DATA_SOURCE"] = "mock"

    def tearDown(self):
        if self._env is None:
            os.environ.pop("RESEARCHGRAPH_DATA_SOURCE", None)
        else:
            os.environ["RESEARCHGRAPH_DATA_SOURCE"] = self._env

    def test_tool_set_matches_member3(self):
        self.assertIs(tools.TOOLS, graph_tools.TOOLS)
        self.assertEqual(set(tools.ADAPTERS), set(graph_tools.TOOLS))

    def test_unknown_tool_is_refused(self):
        result = tools.call_tool("run_aql", {"query": "FOR p IN papers RETURN p"})
        self.assertFalse(result["ok"])
        self.assertIn("Unknown tool", result["error"])

    def test_bad_arguments_are_reported(self):
        result = tools.call_tool("explore_citations", {"paper_id": "W100", "direction": "sideways"})
        self.assertFalse(result["ok"])
        self.assertIn("Invalid arguments", result["error"])

    def test_mock_payload_is_labeled_and_skips_live_queries(self):
        with mock.patch("app.data_source.search_papers_live", side_effect=AssertionError("live")):
            result = tools.call_tool("search_papers", {"keyword": "graph"})
        self.assertTrue(result["ok"])
        self.assertEqual(result["notice"], "MOCK DATA")
        self.assertEqual(result["source"], "mock")
        self.assertEqual(result["data"][0]["paper_id"], "W100")
        self.assertIn("https://doi.org/10.1/abc", json.dumps(result))

    def test_budget_stops_at_five(self):
        budget = graph_tools.ToolBudget()
        results = [tools.call_tool("get_publication_trends", {}, budget) for _ in range(6)]
        self.assertEqual([row["ok"] for row in results], [True] * 5 + [False])
        self.assertIn("limit", results[-1]["error"].lower())

    def test_langchain_tools_are_the_same_six(self):
        wrapped = tools.langchain_tools()
        self.assertEqual([tool.name for tool in wrapped], list(graph_tools.TOOLS))


class GroundingTest(unittest.TestCase):
    def test_missing_api_key_does_not_call_the_model(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "  "}):
            with mock.patch.object(assistant, "_run_agent", side_effect=AssertionError("model called")):
                result = assistant.answer("Who wrote W100?")
        self.assertFalse(result["ok"])
        self.assertIn("OPENAI_API_KEY", result["error"])
        self.assertIsNone(result["answer"])

    def test_reply_without_tools_is_replaced(self):
        text = assistant.guard_answer("Transformers were introduced in 2017 by Vaswani et al.", [])
        self.assertNotIn("2017", text)
        self.assertIn("No database records", text)

    def test_failed_tools_are_reported(self):
        text = assistant.guard_answer(
            "Here is a paper.",
            [{"ok": False, "tool": "search_papers", "error": "ArangoDB is not reachable"}],
        )
        self.assertIn("ArangoDB is not reachable", text)
        self.assertNotIn("Here is a paper", text)

    def test_compose_keeps_tool_links_and_drops_invented_ones(self):
        evidence = [{
            "ok": True,
            "tool": "get_paper_details",
            "source": "mock",
            "notice": "MOCK DATA",
            "data": {
                "paper_id": "W100",
                "title": "Graph  Neural Networks for Citation Analysis",
                "doi": "https://doi.org/10.1/abc",
                "openalex_id": "https://openalex.org/W100",
            },
        }]
        body = assistant.compose_answer(
            "See https://doi.org/10.9/invented and https://doi.org/10.1/abc",
            evidence,
        )
        self.assertIn("MOCK DATA", body)
        self.assertIn("https://doi.org/10.1/abc", body)
        self.assertIn("https://openalex.org/W100", body)
        self.assertIn("link removed", body)
        self.assertNotIn("10.9/invented", body)

    def _answer_from_fake_model(self, model_text: str, evidence: list[dict]) -> str:
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "test-key-not-used"}):
            with mock.patch.object(assistant, "_run_agent", return_value=(model_text, evidence)):
                result = assistant.answer("question")
        self.assertTrue(result["ok"])
        return result["answer"]

    def test_empty_tools_drop_a_fabricated_answer(self):
        evidence = [{
            "ok": True, "tool": "search_papers", "source": "live", "data": [],
            "records": "no matching records found in the database",
        }]
        fake = ("Quantum Entanglement of Widgets (2019) by Dr. Fake Author "
                "https://doi.org/10.9999/fake https://openalex.org/W999999")
        body = self._answer_from_fake_model(fake, evidence)
        for snippet in ("Quantum", "Widgets", "2019", "Fake Author", "10.9999", "W999999"):
            self.assertNotIn(snippet, body)
        self.assertIn("No matching records were found in the database", body)

    def test_mixed_results_keep_only_grounded_claims(self):
        evidence = [{
            "ok": True, "tool": "get_paper_details", "source": "live",
            "data": {
                "paper_id": "W100",
                "title": "Graph  Neural Networks for Citation Analysis",
                "publication_year": 2021,
                "doi": "https://doi.org/10.1/abc",
                "openalex_id": "https://openalex.org/W100",
            },
        }]
        fake = ("Graph Neural Networks for Citation Analysis (2021) "
                "https://doi.org/10.1/abc https://openalex.org/W100. "
                "Also see Invented Paper Title by Zara Myth (2019) "
                "https://doi.org/10.9/nope https://openalex.org/W424242.")
        body = self._answer_from_fake_model(fake, evidence)
        self.assertIn("2021", body)
        self.assertIn("https://doi.org/10.1/abc", body)
        self.assertIn("https://openalex.org/W100", body)
        self.assertIn("W100", body)
        for snippet in ("Invented Paper Title", "Zara Myth", "2019", "10.9/nope", "W424242"):
            self.assertNotIn(snippet, body)

    def test_nonempty_results_keep_a_cited_answer(self):
        evidence = [{
            "ok": True, "tool": "get_paper_details", "source": "mock", "notice": "MOCK DATA",
            "data": {
                "paper_id": "W100",
                "title": "Graph  Neural Networks for Citation Analysis",
                "publication_year": 2021,
                "doi": "https://doi.org/10.1/abc",
                "openalex_id": "https://openalex.org/W100",
            },
        }]
        fake = ("Graph Neural Networks for Citation Analysis was published in 2021. "
                "DOI https://doi.org/10.1/abc. OpenAlex https://openalex.org/W100.")
        body = self._answer_from_fake_model(fake, evidence)
        self.assertIn("MOCK DATA", body)
        self.assertIn("2021", body)
        self.assertIn("https://doi.org/10.1/abc", body)
        self.assertIn("https://openalex.org/W100", body)
        self.assertIn("Citation Analysis", body)

    def test_semantic_tool_returns_live_minilm_results(self):
        payload = [{"paper_id": "W100", "score": 0.9}]
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "live"}):
            with mock.patch("app.data_source.database_reachable", return_value=True):
                with mock.patch("app.data_source.semantic_search_live", return_value=payload):
                    result = tools.call_tool("semantic_search_papers", {"query": "graphs"})
        self.assertTrue(result["ok"])
        self.assertEqual(result["source"], "live")
        self.assertEqual(result["data"], payload)
        self.assertNotIn("notice", result)

    def test_empty_tool_payload_is_labeled(self):
        with mock.patch.dict(os.environ, {"RESEARCHGRAPH_DATA_SOURCE": "mock"}):
            result = tools.call_tool("search_papers", {"keyword": "zzzz-not-a-title"})
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"], [])
        self.assertEqual(result["records"], "no matching records found in the database")
        self.assertEqual(result["notice"], "MOCK DATA")

    def test_answer_uses_tool_messages_from_the_agent(self):
        evidence_row = {
            "ok": True, "tool": "get_publication_trends", "source": "mock", "notice": "MOCK DATA",
            "data": [{"year": 2021, "count": 2}, {"year": 2022, "count": 1}],
        }
        messages = [
            _ToolMessage(content=json.dumps(evidence_row)),
            _AIMessage(content="Two papers in 2021 and one in 2022.", tool_calls=[]),
        ]
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "test-key-not-used"}):
            with mock.patch.object(assistant, "_run_agent",
                                   return_value=(assistant.final_text(messages),
                                                 assistant.evidence_from_messages(messages))):
                result = assistant.answer("How many papers per year?")
        self.assertTrue(result["ok"])
        self.assertIn("MOCK DATA", result["answer"])
        self.assertIn("2021: 2", result["answer"])
        self.assertEqual(result["evidence"][0]["tool"], "get_publication_trends")


if __name__ == "__main__":
    unittest.main()
