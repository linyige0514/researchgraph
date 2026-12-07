"""Offline tests for the ETL (no network, no ArangoDB).  Run:  python -m unittest -v"""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from etl import embed, extract, transform, validate
from etl.common import load_config, read_jsonl, read_json, run_dir
from etl.openalex import OpenAlexClient

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "works_sample.json").read_text())


class FakeResp:
    def __init__(self, payload, status=200):
        self.status_code, self._p, self.headers, self.url, self.text = status, payload, {}, "fake", ""

    def json(self):
        return self._p


class FakeSession:
    """Serves the fixture as /works pages, honouring year filters and cited_by_count sort."""
    def __init__(self, fail_first=0):
        self.calls, self.fail_first = 0, fail_first

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        if self.calls <= self.fail_first:
            return FakeResp({}, status=503)
        filt = params.get("filter", "")
        works = copy.deepcopy(FIXTURE)
        for part in filt.split(","):
            if part.startswith("from_publication_date:"):
                works = [w for w in works if w["publication_date"] >= part.split(":", 1)[1]]
            if part.startswith("to_publication_date:"):
                works = [w for w in works if w["publication_date"] <= part.split(":", 1)[1]]
        works.sort(key=lambda w: -w["cited_by_count"])
        return FakeResp({"meta": {"count": len(works), "next_cursor": None}, "results": works})


def make_cfg(tmp):
    cfg = load_config()
    cfg["paths"]["data_dir"] = str(tmp)
    cfg["corpus"].update({"topic_ids": ["T1"], "from_date": "2021-01-01", "to_date": "2022-12-31",
                          "core_work_limit": 4, "fetch_buffer_per_year": 5})
    cfg["openalex"].update({"polite_delay_seconds": 0, "backoff_base_seconds": 0})
    cfg["embedding"].update({"enabled": True, "provider": "local",
                             "model": "test-model", "dimension": DIM})
    return cfg


DIM = 8  # tests use their own small dimension, independent of config.yaml


def fake_embedder(texts):
    return [[float(len(t) % 7), 1.0] + [0.0] * (DIM - 2) for t in texts]


class CountingEmbedder:
    def __init__(self):
        self.n = 0

    def __call__(self, texts):
        self.n += len(texts)
        return fake_embedder(texts)


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = make_cfg(self.tmp)
        self.run = "run_test"
        client = OpenAlexClient(self.cfg, session=FakeSession(fail_first=1))  # exercises retry
        self.manifest = extract.run_extract(self.cfg, self.run, client=client)
        self.treport = transform.run_transform(self.cfg, self.run)
        self.vreport = validate.run_validate(self.cfg, self.run)
        self.rdir = run_dir(self.cfg, self.run)

    def rows(self, name, stage="validated"):
        return {r["_key"]: r for r in read_jsonl(self.rdir / stage / f"{name}.jsonl")}

    def test_selection_quota_and_determinism(self):
        # 4 works over 2 years -> 2 per year; 2021 tie (50 vs 50) broken by ID, W300 dropped
        self.assertEqual(self.manifest["core_ids"], ["W100", "W200", "W400"])
        self.assertEqual(self.manifest["counts_by_year"], {"2021": 2, "2022": 1})

    def test_abstract_reconstruction_and_nulls(self):
        p = self.rows("papers")
        self.assertEqual(p["W100"]["abstract_text"], "We study graphs and citations")
        self.assertIsNone(p["W200"]["abstract_text"])  # never invented
        self.assertEqual(p["W100"]["title"], "Graph Neural Networks for Citation Analysis")

    def test_citation_direction_stubs_and_self_edges(self):
        cites = {(e["_from"], e["_to"]) for e in self.rows("CITES").values()}
        self.assertIn(("papers/W100", "papers/W200"), cites)
        self.assertNotIn(("papers/W200", "papers/W100"), cites)
        self.assertNotIn(("papers/W100", "papers/W100"), cites)
        stub = self.rows("papers")["W999"]
        self.assertTrue(stub["is_external"] and stub["is_stub"])
        self.assertFalse(stub["is_active"])
        q = read_jsonl(self.rdir / "quarantine.jsonl")
        reasons = {r["reason"] for r in q}
        self.assertIn("self_citation", reasons)
        self.assertIn("reference_invalid_id", reasons)
        self.assertIn("authorship_missing_or_invalid_author_id", reasons)

    def test_authorship_dedup_and_affiliation_evidence(self):
        wrote = [e for e in self.rows("WROTE").values() if e["_to"] == "papers/W100"]
        self.assertEqual(len(wrote), 2)  # duplicate A2 authorship collapsed
        aff = [e for e in self.rows("AFFILIATED_WITH").values() if e["_from"] == "authors/A2"]
        self.assertEqual({e["evidence_paper_id"] for e in aff}, {"W100", "W400"})
        # Institution I10 paper count must be by distinct evidence paper, not edges
        i10 = {e["evidence_paper_id"] for e in self.rows("AFFILIATED_WITH").values()
               if e["_to"] == "institutions/I10"}
        self.assertEqual(i10, {"W100", "W400"})

    def test_entity_merge_first_nonnull_wins(self):
        self.assertEqual(self.rows("authors")["A2"]["orcid"], "https://orcid.org/0000-0001")
        self.assertEqual(self.rows("institutions")["I10"]["display_name"], "Northeastern University")

    def test_published_in_cardinality(self):
        pub = self.rows("PUBLISHED_IN")
        froms = [e["_from"] for e in pub.values()]
        self.assertEqual(len(froms), len(set(froms)))
        self.assertNotIn("papers/W200", froms)  # missing source -> no edge

    def test_validation_passes_and_no_dangling(self):
        self.assertTrue(self.vreport["passed"])
        handles = {f"{c}/{k}" for c in ("papers", "authors", "institutions", "topics", "sources")
                   for k in self.rows(c)}
        for e in ("WROTE", "CITES", "AFFILIATED_WITH", "HAS_TOPIC", "PUBLISHED_IN"):
            for r in self.rows(e).values():
                self.assertIn(r["_from"], handles)
                self.assertIn(r["_to"], handles)

    def test_validation_quarantines_dangling_edge(self):
        norm = self.rdir / "normalized" / "CITES.jsonl"
        with open(norm, "a") as f:
            f.write(json.dumps({"_key": "x", "_from": "papers/W100", "_to": "papers/W777",
                                "origin_work_id": "W100", "ingested_at": "t", "last_seen_run_id": "r"}) + "\n")
        rep = validate.run_validate(self.cfg, self.run)
        self.assertEqual(rep["quarantined"].get("dangling_endpoint"), 1)

    def test_transform_is_idempotent(self):
        before = {n: set(self.rows(n, "normalized")) for n in ("papers", "CITES", "WROTE", "AFFILIATED_WITH")}
        transform.run_transform(self.cfg, self.run)
        after = {n: set(self.rows(n, "normalized")) for n in before}
        self.assertEqual(before, after)

    def test_embedding_reuse_and_regeneration(self):
        e1 = CountingEmbedder()
        r1 = embed.run_embed(self.cfg, self.run, embedder=e1)
        self.assertEqual(r1["generated"], 3)  # W100 title+abstract, W200 title only, W400
        e2 = CountingEmbedder()
        r2 = embed.run_embed(self.cfg, self.run, embedder=e2)
        self.assertEqual((r2["generated"], r2["reused"], e2.n), (0, 3, 0))
        # change a title -> only that paper re-embeds
        works = list(read_jsonl(self.rdir / "works_core.jsonl"))
        works[0]["title"] = "A changed title"
        from etl.common import write_jsonl
        write_jsonl(self.rdir / "works_core.jsonl", works)
        transform.run_transform(self.cfg, self.run)
        validate.run_validate(self.cfg, self.run)
        e3 = CountingEmbedder()
        r3 = embed.run_embed(self.cfg, self.run, embedder=e3)
        self.assertEqual(r3["generated"], 1)

    def test_extract_resume_uses_checkpoint(self):
        session = FakeSession()
        client = OpenAlexClient(self.cfg, session=session)
        extract.run_extract(self.cfg, self.run, client=client)
        self.assertEqual(session.calls, 0)  # all windows already done -> nothing re-fetched


if __name__ == "__main__":
    unittest.main()


class RefreshTest(unittest.TestCase):
    """P4: the weekly refresh re-fetches exactly the tracked IDs and re-embeds nothing that did not change."""

    def test_refresh_refetches_tracked_ids_and_reuses_embeddings(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = make_cfg(tmp)
        client = OpenAlexClient(cfg, session=FakeSession())
        extract.run_extract(cfg, "run_a", client=client)
        transform.run_transform(cfg, "run_a")
        validate.run_validate(cfg, "run_a")
        embed.run_embed(cfg, "run_a", embedder=CountingEmbedder())

        m = extract.run_extract(cfg, "run_b", client=OpenAlexClient(cfg, session=FakeSession()),
                                from_manifest_run="run_a")
        self.assertEqual(m["mode"], "refresh_tracked")
        self.assertEqual(m["core_ids"], ["W100", "W200", "W400"])  # untracked W300 is not pulled in
        self.assertEqual(m["missing_on_refresh"], [])
        transform.run_transform(cfg, "run_b")
        self.assertTrue(validate.run_validate(cfg, "run_b")["passed"])
        e = CountingEmbedder()
        r = embed.run_embed(cfg, "run_b", embedder=e)
        self.assertEqual((r["generated"], r["reused"], e.n), (0, 3, 0))


class DeduplicationTest(unittest.TestCase):
    """P4: the same paper loaded twice (preprint + journal version) is selected only once."""

    @staticmethod
    def w(key, title, year, cited):
        return {"id": f"https://openalex.org/{key}", "title": title, "publication_year": year,
                "cited_by_count": cited}

    def pools(self):
        y21 = {k: self.w(k, t, 2021, c) for k, t, c in [
            ("W1", "Learning Transferable Visual Models From Natural Language", 900),
            ("W2", "Graph Attention Networks for Molecular Property Prediction", 50),
            ("W3", "Introduction", 40), ("W4", "A Survey of Adversarial Robustness Methods", 30)]}
        y22 = {k: self.w(k, t, 2022, c) for k, t, c in [
            ("W5", "Learning transferable visual models from natural language.", 400),   # journal copy of W1
            ("W6", "Introduction", 300), ("W7", "Clinical Language Model for Health Records", 200),
            ("W8", "Scaling Laws for Neural Language Models in Practice", 100)]}
        return [(2021, 2, y21), (2022, 2, y22)]

    def test_same_title_across_years_keeps_most_cited_and_refills(self):
        sel, dec = extract.select_unique(self.pools(), [], [])
        keys = [w["id"].rsplit("/", 1)[1] for w in sel]
        self.assertEqual(keys, ["W1", "W2", "W6", "W7"])  # W5 dropped, W7 takes its slot
        self.assertEqual([(d["dropped"], d["kept"], d["reason"]) for d in dec], [("W5", "W1", "same_title")])

    def test_short_generic_titles_are_not_merged(self):
        sel, _ = extract.select_unique([(2021, 3, self.pools()[0][2]), (2022, 3, self.pools()[1][2])], [], [])
        keys = {w["id"].rsplit("/", 1)[1] for w in sel}
        self.assertTrue({"W3", "W6"} <= keys)  # both "Introduction" papers stay

    def test_known_duplicates_and_exclusions_from_config(self):
        sel, dec = extract.select_unique(self.pools(), [["W7", "W2"]], ["W6"])
        keys = [w["id"].rsplit("/", 1)[1] for w in sel]
        # W7 (200 citations) is kept over its listed duplicate W2 (50); W6 excluded; W3 fills 2021
        self.assertEqual(keys, ["W1", "W3", "W7", "W8"])
        reasons = {d["dropped"]: d["reason"] for d in dec}
        self.assertEqual(reasons, {"W5": "same_title", "W6": "excluded_by_config", "W2": "known_duplicate"})
