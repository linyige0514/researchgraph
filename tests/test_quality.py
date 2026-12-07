"""Offline tests for the data-quality report (no ArangoDB needed)."""
import tempfile
import unittest
from pathlib import Path

from etl import quality
from etl.common import load_config, run_dir


def vec(*xs, dim=8):
    v = list(xs) + [0.0] * (dim - len(xs))
    return v


class FakeAQL:
    def __init__(self, core, emb):
        self.core, self.emb = core, emb

    def execute(self, q, bind_vars=None):
        if "has_title" in q:
            return iter(self.core)
        if "RETURN [p._key, p.embedding, p.title]" in q:
            return iter(self.emb)
        if "FOR x IN authors COLLECT AGGREGATE" in q:
            return iter([{"n": 10, "no_name": 1, "orcid": 4}])
        if "FOR x IN institutions COLLECT AGGREGATE" in q:
            return iter([{"n": 4, "no_name": 0, "country": 3, "typed": 4}])
        if "FOR x IN sources COLLECT AGGREGATE" in q:
            return iter([{"n": 2, "no_name": 0, "typed": 2, "issn": 1}])
        if "COLLECT c = x.country_code" in q:
            return iter([{"country": "US", "institutions": 2}])
        if "COLLECT internal" in q:
            return iter([{"internal": True, "n": 3}, {"internal": False, "n": 9}])
        if "cited_in_corpus" in q:
            return iter([{"key": "W1", "title": "Graph nets", "year": 2021, "cited_in_corpus": 2,
                          "cited_by_count_openalex": 50}])
        if "COLLECT WITH COUNT INTO n RETURN n" in q:
            return iter([0])
        raise AssertionError("unexpected query: " + q[:80])


class FakeDB:
    def __init__(self, core, emb):
        self.aql = FakeAQL(core, emb)


def row(key, title, year, doi=None, abstract=True, authors=2, refs=3, venue=1):
    return {"key": key, "title": title, "year": year, "doi": doi, "has_title": bool(title),
            "has_abstract": abstract, "has_doi": doi is not None, "has_date": True, "has_cited_by": True,
            "has_embedding": True, "cited_by": 10, "authors": authors, "topics": 3, "refs": refs, "venue": venue}


class HelperTest(unittest.TestCase):
    def test_describe(self):
        d = quality.describe([1, 2, 3, 4, 100])
        self.assertEqual((d["min"], d["median"], d["max"], d["p90"]), (1, 3, 100, 100))
        self.assertEqual(quality.describe([]), {"n": 0})

    def test_title_and_doi_duplicates(self):
        rows = [{"key": "W1", "title": "Attention Is All You Need!", "doi": "https://doi.org/10.1/A"},
                {"key": "W2", "title": "attention is all you need", "doi": "https://doi.org/10.1/a"},
                {"key": "W3", "title": "Something else", "doi": None}]
        groups = quality.duplicate_groups(rows, "title", quality.normalize_title)
        self.assertEqual([[r["key"] for r in g] for g in groups], [["W1", "W2"]])
        dois = quality.duplicate_groups(rows, "doi", lambda d: (d or "").lower())
        self.assertEqual(len(dois), 1)

    def test_near_duplicates(self):
        pairs = quality.near_duplicates(["W1", "W2", "W3"], [vec(1, 0), vec(0.999, 0.01), vec(0, 1)])
        self.assertEqual([(a, b) for a, b, _ in pairs], [("W1", "W2")])

    def test_retrieval_check(self):
        keys = ["W1", "W2", "W3"]
        vecs = [vec(1, 0), vec(0, 1), vec(0.7, 0.7)]
        titles = {"W1": "Graph neural networks", "W2": "Machine translation", "W3": "Graph translation"}
        embed = lambda qs: [vec(1, 0) for _ in qs]
        out = quality.retrieval_check(keys, vecs, titles, embed, checks=[("graphs", r"graph")], k=2)
        self.assertEqual(out[0]["top"][0]["key"], "W1")
        self.assertEqual(out[0]["precision_at_k"], 1.0)


class ReportTest(unittest.TestCase):
    def test_report_end_to_end(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = load_config()
        cfg["paths"]["data_dir"] = str(tmp)
        cfg["embedding"].update({"model": "test-model", "dimension": 8})
        core = [row("W1", "Graph Neural Networks", 2021, doi="https://doi.org/10.1/x"),
                row("W2", "graph neural networks.", 2022, abstract=False, refs=0),
                row("W3", "Machine Translation", 2022, venue=0, doi="https://doi.org/10.1/X")]
        emb = [["W1", vec(1, 0), "Graph Neural Networks"], ["W2", vec(1, 0.001), "graph neural networks."],
               ["W3", vec(0, 1), "Machine Translation"]]
        embed = lambda qs: [vec(1, 0) for _ in qs]
        rep = quality.run_quality(cfg, "run_q", db=FakeDB(core, emb), embedder=embed)
        self.assertEqual(rep["core_papers"], 3)
        self.assertEqual(rep["completeness_pct"]["abstract"], 66.7)
        self.assertEqual(rep["coverage_gaps"]["no_references"]["examples"], ["W2"])
        self.assertEqual(rep["coverage_gaps"]["no_venue"]["examples"], ["W3"])
        self.assertEqual(rep["duplicates"]["same_title_group_count"], 1)
        self.assertEqual(len(rep["duplicates"]["same_doi_groups"]), 1)
        self.assertEqual(rep["duplicates"]["near_duplicate_pair_count"], 1)
        self.assertTrue(rep["duplicates"]["near_duplicate_pairs"][0]["same_normalized_title"])
        md = (run_dir(cfg, "run_q") / "quality_report.md").read_text()
        self.assertIn("## 5. Duplicate detection", md)
        self.assertIn("Mean precision@5", md)


if __name__ == "__main__":
    unittest.main()
