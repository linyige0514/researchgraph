"""Offline tests for graph/ (Member 3). No ArangoDB needed.

The shared fixture (tests/fixtures/works_sample.json) is run through the real ETL
(extract -> transform -> validate), and the validated documents and edges become a small
in-memory graph. The database-access functions in graph/ are patched to read from it, so these
tests check the Python logic (limits, scope, stubs, notices, return shapes) against known answers.
The AQL itself is exercised against a live database with `python -m graph.demo`.

Known answers in the fixture (core papers W100, W200, W400; W999 is an external stub):
  CITES: W100 -> W200, W100 -> W999, W400 -> W100, W400 -> W999
  WROTE: A1 -> W100, W200;  A2 -> W100 (listed twice in the source, collapsed), W400
  AFFILIATED_WITH to I10: A1 via W100, A2 via W100, A2 via W400  -> 3 edges, 2 distinct papers
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from etl import extract, transform, validate
from etl.common import read_jsonl, run_dir
from etl.openalex import OpenAlexClient
from graph import citations, collaborators, institutions, tools
from tests.test_etl_pipeline import FakeSession, make_cfg


class FixtureGraph:
    def __init__(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = make_cfg(tmp)
        run = "run_graph_test"
        extract.run_extract(cfg, run, client=OpenAlexClient(cfg, session=FakeSession()))
        transform.run_transform(cfg, run)
        validate.run_validate(cfg, run)
        vdir = run_dir(cfg, run) / "validated"
        self.docs = {c: {d["_key"]: d for d in read_jsonl(vdir / f"{c}.jsonl")}
                     for c in ("papers", "authors", "institutions")}
        self.edges = {e: list(read_jsonl(vdir / f"{e}.jsonl"))
                      for e in ("CITES", "WROTE", "AFFILIATED_WITH")}

    @staticmethod
    def core(p):
        return p is not None and p["is_external"] is False and p["is_active"] is True

    def paper(self, key):
        return self.docs["papers"].get(key)

    # --- stand-ins for the AQL in graph/citations.py
    def fetch_root(self, key):
        p = self.paper(key)
        return {f: p.get(f) for f in citations.NODE_FIELDS} if p else None

    def fetch_level(self, handles, direction):
        rows = []
        for h in handles:
            for e in self.edges["CITES"]:
                other = None
                if direction in ("references", "both") and e["_from"] == h:
                    other = e["_to"]
                if direction in ("cited_by", "both") and e["_to"] == h:
                    other = e["_from"]
                if other:
                    p = self.paper(other.split("/", 1)[1])
                    rows.append({"from": e["_from"], "to": e["_to"],
                                 "node": {f: p.get(f) for f in citations.NODE_FIELDS}})
        return rows

    # --- stand-ins for the AQL in graph/collaborators.py
    def author_core_papers(self, akey):
        return {e["_to"].split("/", 1)[1] for e in self.edges["WROTE"]
                if e["_from"] == f"authors/{akey}" and self.core(self.paper(e["_to"].split("/", 1)[1]))}

    def core_paper_count(self, akey):
        return len(self.author_core_papers(akey))

    def collaborators(self, akey, limit):
        mine = self.author_core_papers(akey)
        shared = {}
        for e in self.edges["WROTE"]:
            co, pk = e["_from"].split("/", 1)[1], e["_to"].split("/", 1)[1]
            if co != akey and pk in mine:
                shared.setdefault(co, set()).add(pk)
        ranked = sorted(shared.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:limit]
        return [{"author_id": k, "display_name": self.docs["authors"][k]["display_name"],
                 "openalex_id": self.docs["authors"][k]["openalex_id"],
                 "shared_paper_count": len(v), "example_paper_ids": sorted(v)[:5]}
                for k, v in ranked]

    def author_details(self, akey):
        a = self.docs["authors"].get(akey)
        return {"author_id": akey, "display_name": a["display_name"]} if a else None

    # --- stand-in for the AQL in graph/institutions.py
    def institutions_aql(self, query, **bind):
        groups = {}
        for e in self.edges["AFFILIATED_WITH"]:
            p = self.paper(e["evidence_paper_id"])
            if not self.core(p):
                continue
            if bind["year_from"] is not None and p["publication_year"] < bind["year_from"]:
                continue
            if bind["year_to"] is not None and p["publication_year"] > bind["year_to"]:
                continue
            if "inst_handle" in bind and e["_to"] != bind["inst_handle"]:
                continue
            g = groups.setdefault(e["_to"], (set(), set()))
            g[0].add(e["evidence_paper_id"])
            g[1].add(e["_from"])
        if "inst_handle" in bind:
            papers, authors = groups.get(bind["inst_handle"], (set(), set()))
            return [{"paper_count": len(papers), "author_count": len(authors)}]
        rows = [{"institution_id": i.split("/", 1)[1], "paper_count": len(p), "author_count": len(a)}
                for i, (p, a) in groups.items()]
        return sorted(rows, key=lambda r: (-r["paper_count"], r["institution_id"]))[:bind["limit"]]


G = None


def setUpModule():
    global G
    G = FixtureGraph()


class GraphTestBase(unittest.TestCase):
    def setUp(self):
        patches = [
            mock.patch.object(citations, "_fetch_root", G.fetch_root),
            mock.patch.object(citations, "_fetch_level", G.fetch_level),
            mock.patch.object(collaborators, "_query_core_paper_count", G.core_paper_count),
            mock.patch.object(collaborators, "_query_collaborators", G.collaborators),
            mock.patch.object(collaborators, "get_author_details", G.author_details),
            mock.patch.object(institutions, "aql", G.institutions_aql),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)


class ExploreCitationsTest(GraphTestBase):
    def test_direction_references_depth_1(self):
        r = citations.explore_citations("W400", depth=1, direction="references", scope="all")
        self.assertEqual({n["id"] for n in r["nodes"]}, {"W400", "W100", "W999"})
        self.assertEqual({(e["source"], e["target"]) for e in r["edges"]},
                         {("W400", "W100"), ("W400", "W999")})

    def test_edges_always_point_citing_to_cited(self):
        r = citations.explore_citations("W100", depth=1, direction="cited_by")
        self.assertEqual([(e["source"], e["target"]) for e in r["edges"]], [("W400", "W100")])

    def test_depth_2_reaches_second_hop_and_records_depth(self):
        r = citations.explore_citations("W400", depth=2, direction="references")
        depth = {n["id"]: n["depth"] for n in r["nodes"]}
        self.assertEqual(depth, {"W400": 0, "W100": 1, "W200": 2})
        self.assertIn(("W100", "W200"), {(e["source"], e["target"]) for e in r["edges"]})

    def test_depth_capped_at_2_with_notice(self):
        r = citations.explore_citations("W400", depth=5)
        self.assertEqual(r["depth"], 2)
        self.assertTrue(any("capped" in n for n in r["notices"]))

    def test_core_scope_hides_stub_with_notice(self):
        r = citations.explore_citations("W400", depth=1, direction="references", scope="core")
        self.assertNotIn("W999", {n["id"] for n in r["nodes"]})
        self.assertTrue(any("non-core" in n for n in r["notices"]))

    def test_all_scope_marks_stub_and_stops_there(self):
        r = citations.explore_citations("W400", depth=2, direction="references", scope="all")
        stub = next(n for n in r["nodes"] if n["id"] == "W999")
        self.assertTrue(stub["is_stub"])
        self.assertFalse(stub["is_core"])
        self.assertTrue(any("stubs" in n for n in r["notices"]))

    def test_node_cap(self):
        r = citations.explore_citations("W400", depth=2, scope="all", max_nodes=2)
        self.assertEqual(len(r["nodes"]), 2)
        self.assertTrue(r["truncated"])
        ids = {n["id"] for n in r["nodes"]}
        for e in r["edges"]:  # no edge may point at a node that was cut
            self.assertIn(e["source"], ids)
            self.assertIn(e["target"], ids)

    def test_no_citations_notice(self):
        r = citations.explore_citations("W200", depth=1, direction="references")
        self.assertEqual(r["edges"], [])
        self.assertTrue(any("No citations found" in n for n in r["notices"]))

    def test_unknown_and_invalid_ids(self):
        self.assertFalse(citations.explore_citations("W123456")["found"])
        self.assertFalse(citations.explore_citations("A1")["found"])
        self.assertEqual(citations.explore_citations("https://openalex.org/W100")["paper_id"], "W100")

    def test_bad_direction_rejected(self):
        with self.assertRaises(ValueError):
            citations.explore_citations("W100", direction="sideways")

    def test_nodes_carry_evidence_links(self):
        r = citations.explore_citations("W400", depth=1, direction="references")
        w100 = next(n for n in r["nodes"] if n["id"] == "W100")
        self.assertEqual(w100["openalex_id"], "https://openalex.org/W100")
        self.assertEqual(w100["doi"], "https://doi.org/10.1/abc")


class FindCollaboratorsTest(GraphTestBase):
    def test_shared_papers_are_distinct(self):
        r = collaborators.find_collaborators("A1")
        self.assertEqual(r["core_paper_count"], 2)
        self.assertEqual([(c["author_id"], c["shared_paper_count"]) for c in r["collaborators"]],
                         [("A2", 1)])  # A2 is listed twice on W100 but counts once
        self.assertEqual(r["collaborators"][0]["example_paper_ids"], ["W100"])

    def test_symmetry(self):
        r = collaborators.find_collaborators("A2")
        self.assertEqual([(c["author_id"], c["shared_paper_count"]) for c in r["collaborators"]],
                         [("A1", 1)])

    def test_invalid_and_unknown_author(self):
        self.assertIsNone(collaborators.find_collaborators("W100")["author"])
        r = collaborators.find_collaborators("A424242")
        self.assertIsNone(r["author"])
        self.assertTrue(r["notices"])


class InstitutionCountsTest(GraphTestBase):
    def test_distinct_evidence_papers_not_edges(self):
        top = institutions.get_top_institutions()
        i10 = next(r for r in top if r["institution_id"] == "I10")
        self.assertEqual(i10["paper_count"], 2)   # 3 AFFILIATED_WITH edges, 2 distinct papers
        self.assertEqual(i10["author_count"], 2)

    def test_year_filter_and_single_institution(self):
        self.assertEqual(institutions.get_institution_paper_count("I10", year_from=2022)["paper_count"], 1)
        self.assertEqual(institutions.get_institution_paper_count("I20")["paper_count"], 1)
        self.assertIsNone(institutions.get_institution_paper_count("not-an-id"))


class ToolsTest(GraphTestBase):
    def test_six_tools_registered(self):
        self.assertEqual(set(tools.TOOLS), {
            "search_papers", "semantic_search_papers", "get_paper_details",
            "find_collaborators", "explore_citations", "get_publication_trends"})

    def test_unknown_tool_refused(self):
        r = tools.call_tool("run_aql", {"query": "FOR p IN papers REMOVE p IN papers"})
        self.assertFalse(r["ok"])

    def test_bad_arguments_reported_not_raised(self):
        self.assertFalse(tools.call_tool("explore_citations", {"paper_id": "W100", "direction": "x"})["ok"])
        self.assertFalse(tools.call_tool("find_collaborators", {"nope": 1})["ok"])

    def test_call_tool_returns_data(self):
        r = tools.call_tool("explore_citations", {"paper_id": "W400", "depth": 1})
        self.assertTrue(r["ok"])
        self.assertIn("nodes", r["data"])

    def test_budget_limits_five_calls_per_turn(self):
        budget = tools.ToolBudget()
        results = [tools.call_tool("find_collaborators", {"author_id": "A1"}, budget) for _ in range(6)]
        self.assertEqual([r["ok"] for r in results], [True] * 5 + [False])


class BindVariableTest(unittest.TestCase):
    def test_user_input_never_formatted_into_aql(self):
        seen = []

        def fake_aql(query, **bind):
            seen.append((query, bind))
            return []
        evil = "A1' || 1==1"
        with mock.patch.object(citations, "aql", fake_aql), \
                mock.patch.object(institutions, "aql", fake_aql):
            citations.explore_citations("W100", direction="both")
            institutions.get_institution_paper_count("I10")
        for query, bind in seen:
            self.assertNotIn("W100", query)
            self.assertNotIn("I10", query)
        self.assertIsNone(collaborators.find_collaborators(evil)["author"])


if __name__ == "__main__":
    unittest.main()
