"""Data-quality report on the loaded database (P4: check data quality, find and resolve problems).

Reads the live database and the latest run's artifacts, then writes
quality_report.json and quality_report.md into the run directory. Sections:
  1. Field completeness of active core papers
  2. Per-paper relationship coverage (authors, topics, references, venue)
  3. Entity quality (authors, institutions, sources)
  4. Graph integrity and coverage (orphans, internal citations, most-cited core papers)
  5. Duplicate detection (same DOI, same normalized title, near-identical embeddings)
  6. Embedding sanity and a fixed semantic-retrieval check (P2 testing plan)
  7. Quarantine summary from the transform/validate stages
"""
from __future__ import annotations

import logging
import math
import re
import statistics
from collections import defaultdict
from typing import Callable

from .common import normalize_title, read_json, read_jsonl, run_dir, utc_now, write_json

log = logging.getLogger(__name__)

CORE = "p.is_external == false AND p.is_active == true"

# Fixed query set for the retrieval check: (query, regex a relevant title should match)
RETRIEVAL_CHECKS = [
    ("graph neural networks for node classification", r"graph"),
    ("adversarial attacks and robustness of deep networks", r"adversar|robust|attack"),
    ("explainable artificial intelligence and interpretability", r"explain|interpret|xai"),
    ("reinforcement learning for robot control", r"reinforcement|robot|policy|control"),
    ("few-shot learning and domain adaptation", r"few-shot|few shot|domain|adapt|meta-learn|transfer"),
    ("large language models", r"language model|llm|gpt|transformer|bert|chatgpt"),
    ("neural machine translation", r"translat"),
    ("fairness and bias in machine learning", r"fair|bias"),
]
NEAR_DUP_THRESHOLD = 0.97


# ---------------------------------------------------------------- pure helpers (unit-tested)
def pct(n: int, d: int) -> float:
    return round(100.0 * n / d, 1) if d else 0.0


def describe(values: list[float]) -> dict:
    """min / median / mean / 90th percentile / max of a list of numbers."""
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return {"n": 0}
    p90 = vals[min(len(vals) - 1, math.ceil(0.9 * len(vals)) - 1)]
    return {"n": len(vals), "min": vals[0], "median": statistics.median(vals),
            "mean": round(statistics.fmean(vals), 2), "p90": p90, "max": vals[-1]}


def duplicate_groups(rows: list[dict], field: str, normalizer: Callable = lambda x: x) -> list[list[dict]]:
    """Groups of rows that share a non-empty (normalized) value of `field`."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        v = normalizer(r.get(field))
        if v:
            groups[v].append(r)
    return sorted((g for g in groups.values() if len(g) > 1), key=lambda g: -len(g))


def near_duplicates(keys: list[str], vectors, threshold: float = NEAR_DUP_THRESHOLD) -> list[tuple]:
    """Pairs of papers whose normalized embeddings have cosine similarity >= threshold."""
    import numpy as np
    if len(keys) < 2:
        return []
    m = np.asarray(vectors, dtype="float32")
    m = m / np.clip(np.linalg.norm(m, axis=1, keepdims=True), 1e-12, None)
    sims = m @ m.T
    iu = np.triu_indices(len(keys), k=1)
    hits = np.where(sims[iu] >= threshold)[0]
    pairs = [(keys[iu[0][h]], keys[iu[1][h]], float(sims[iu][h])) for h in hits]
    return sorted(pairs, key=lambda p: -p[2])


def retrieval_check(keys: list[str], vectors, titles: dict[str, str], embed: Callable,
                    checks=RETRIEVAL_CHECKS, k: int = 5) -> list[dict]:
    """For each fixed query, rank papers by cosine similarity and score precision@k
    as the share of the top-k titles matching the topic pattern."""
    import numpy as np
    m = np.asarray(vectors, dtype="float32")
    m = m / np.clip(np.linalg.norm(m, axis=1, keepdims=True), 1e-12, None)
    qv = np.asarray(embed([q for q, _ in checks]), dtype="float32")
    qv = qv / np.clip(np.linalg.norm(qv, axis=1, keepdims=True), 1e-12, None)
    out = []
    for (q, pattern), v in zip(checks, qv):
        scores = m @ v
        top = np.argsort(-scores)[:k]
        hits = [{"key": keys[i], "title": titles.get(keys[i]), "score": round(float(scores[i]), 3),
                 "relevant": bool(re.search(pattern, (titles.get(keys[i]) or "").lower()))} for i in top]
        out.append({"query": q, "precision_at_k": sum(h["relevant"] for h in hits) / k, "top": hits})
    return out


# ---------------------------------------------------------------- database sections
def _q(db, query: str, **bind) -> list:
    return list(db.aql.execute(query, bind_vars=bind))


def _one(db, query: str, default=0, **bind):
    rows = _q(db, query, **bind)
    return rows[0] if rows and rows[0] is not None else default


def _core_rows(db) -> list[dict]:
    return _q(db, f"""
        FOR p IN papers FILTER {CORE}
          RETURN {{
            key: p._key, title: p.title, year: p.publication_year, doi: p.doi,
            has_title: p.title != null, has_abstract: p.abstract_text != null,
            has_doi: p.doi != null, has_date: p.publication_date != null,
            has_cited_by: p.cited_by_count != null, has_embedding: p.embedding != null,
            cited_by: p.cited_by_count,
            authors: LENGTH(FOR v IN 1 INBOUND p WROTE RETURN 1),
            topics: LENGTH(FOR v IN 1 OUTBOUND p HAS_TOPIC RETURN 1),
            refs: LENGTH(FOR v IN 1 OUTBOUND p CITES RETURN 1),
            venue: LENGTH(FOR v IN 1 OUTBOUND p PUBLISHED_IN RETURN 1)
          }}""")


def _entity_quality(db) -> dict:
    a = _one(db, """FOR x IN authors COLLECT AGGREGATE n = SUM(1),
                    no_name = SUM(x.display_name == null ? 1 : 0), orcid = SUM(x.orcid != null ? 1 : 0)
                  RETURN {n, no_name, orcid}""", default={"n": 0, "no_name": 0, "orcid": 0})
    i = _one(db, """FOR x IN institutions COLLECT AGGREGATE n = SUM(1),
                    no_name = SUM(x.display_name == null ? 1 : 0), country = SUM(x.country_code != null ? 1 : 0),
                    typed = SUM(x.institution_type != null ? 1 : 0)
                  RETURN {n, no_name, country, typed}""",
             default={"n": 0, "no_name": 0, "country": 0, "typed": 0})
    s = _one(db, """FOR x IN sources COLLECT AGGREGATE n = SUM(1),
                    no_name = SUM(x.display_name == null ? 1 : 0), typed = SUM(x.source_type != null ? 1 : 0),
                    issn = SUM(x.issn_l != null ? 1 : 0)
                  RETURN {n, no_name, typed, issn}""",
             default={"n": 0, "no_name": 0, "typed": 0, "issn": 0})
    countries = _q(db, """FOR x IN institutions FILTER x.country_code != null
                            COLLECT c = x.country_code WITH COUNT INTO n SORT n DESC LIMIT 8
                            RETURN {country: c, institutions: n}""")
    return {"authors": a, "institutions": i, "sources": s, "top_institution_countries": countries}


def _graph_quality(db) -> dict:
    orphans = {
        "authors_without_papers": _one(db, """FOR x IN authors
            FILTER LENGTH(FOR e IN WROTE FILTER e._from == x._id LIMIT 1 RETURN 1) == 0
            COLLECT WITH COUNT INTO n RETURN n"""),
        "institutions_without_affiliations": _one(db, """FOR x IN institutions
            FILTER LENGTH(FOR e IN AFFILIATED_WITH FILTER e._to == x._id LIMIT 1 RETURN 1) == 0
            COLLECT WITH COUNT INTO n RETURN n"""),
        "topics_without_papers": _one(db, """FOR x IN topics
            FILTER LENGTH(FOR e IN HAS_TOPIC FILTER e._to == x._id LIMIT 1 RETURN 1) == 0
            COLLECT WITH COUNT INTO n RETURN n"""),
        "stubs_not_cited": _one(db, """FOR p IN papers FILTER p.is_stub == true
            FILTER LENGTH(FOR e IN CITES FILTER e._to == p._id LIMIT 1 RETURN 1) == 0
            COLLECT WITH COUNT INTO n RETURN n"""),
    }
    split = {str(r["internal"]).lower(): r["n"] for r in _q(db, """FOR e IN CITES
        LET t = DOCUMENT(e._to) COLLECT internal = (t.is_external == false) WITH COUNT INTO n
        RETURN {internal, n}""")}
    top_cited = _q(db, f"""FOR e IN CITES
        LET t = DOCUMENT(e._to) FILTER t.is_external == false
        COLLECT k = t._key WITH COUNT INTO n SORT n DESC, k ASC LIMIT 10
        LET p = DOCUMENT(CONCAT("papers/", k))
        RETURN {{key: k, title: p.title, year: p.publication_year, cited_in_corpus: n,
                 cited_by_count_openalex: p.cited_by_count}}""")
    return {"orphans": orphans,
            "citations_to_core": split.get("true", 0), "citations_to_stubs": split.get("false", 0),
            "top_cited_within_corpus": top_cited}


def _embeddings(db, model: str) -> tuple[list[str], list, dict]:
    rows = _q(db, f"""FOR p IN papers FILTER {CORE} AND p.embedding != null AND p.embedding_model == @model
                      SORT p._key RETURN [p._key, p.embedding, p.title]""", model=model)
    return [r[0] for r in rows], [r[1] for r in rows], {r[0]: r[2] for r in rows}


# ---------------------------------------------------------------- main
def run_quality(cfg: dict, run_id: str, db=None, embedder=None) -> dict:
    from .load import get_db
    db = db or get_db(write=True)
    rdir = run_dir(cfg, run_id)
    model = cfg["embedding"]["model"]
    rows = _core_rows(db)
    n = len(rows)

    completeness = {f: pct(sum(r[f"has_{f}"] for r in rows), n)
                    for f in ("title", "abstract", "doi", "date", "cited_by", "embedding")}
    completeness["venue"] = pct(sum(r["venue"] > 0 for r in rows), n)
    completeness["authors"] = pct(sum(r["authors"] > 0 for r in rows), n)
    completeness["topics"] = pct(sum(r["topics"] > 0 for r in rows), n)
    completeness["references"] = pct(sum(r["refs"] > 0 for r in rows), n)
    by_year: dict[str, dict] = {}
    for y in sorted({r["year"] for r in rows if r["year"] is not None}):
        yr = [r for r in rows if r["year"] == y]
        by_year[str(y)] = {"papers": len(yr), "abstract_pct": pct(sum(r["has_abstract"] for r in yr), len(yr)),
                           "doi_pct": pct(sum(r["has_doi"] for r in yr), len(yr)),
                           "median_refs": statistics.median([r["refs"] for r in yr])}
    distributions = {"authors_per_paper": describe([r["authors"] for r in rows]),
                     "topics_per_paper": describe([r["topics"] for r in rows]),
                     "references_per_paper": describe([r["refs"] for r in rows]),
                     "cited_by_count": describe([r["cited_by"] for r in rows])}
    gaps = {"no_authors": [r["key"] for r in rows if r["authors"] == 0],
            "no_references": [r["key"] for r in rows if r["refs"] == 0],
            "no_venue": [r["key"] for r in rows if r["venue"] == 0]}

    doi_dups = duplicate_groups(rows, "doi", lambda d: (d or "").lower().strip())
    title_dups = duplicate_groups(rows, "title", normalize_title)

    keys, vecs, titles = _embeddings(db, model)
    emb = {"papers_with_vectors": len(keys)}
    near, retrieval = [], []
    if keys:
        import numpy as np
        norms = np.linalg.norm(np.asarray(vecs, dtype="float32"), axis=1)
        emb.update({"dimension": len(vecs[0]), "norm_min": round(float(norms.min()), 4),
                    "norm_max": round(float(norms.max()), 4)})
        near = near_duplicates(keys, vecs)
        if embedder is None:
            from .embed import make_embedder
            embedder = make_embedder(cfg["embedding"])
        retrieval = retrieval_check(keys, vecs, titles, embedder)
    near_rows = [{"a": a, "b": b, "similarity": round(s, 4), "title_a": titles.get(a), "title_b": titles.get(b),
                  "same_normalized_title": normalize_title(titles.get(a)) == normalize_title(titles.get(b))}
                 for a, b, s in near[:25]]

    tr = read_json(rdir / "transform_report.json", {}) or {}
    vr = read_json(rdir / "validate_report.json", {}) or {}
    quarantine_examples = defaultdict(list)
    for q in read_jsonl(rdir / "quarantine.jsonl"):
        if len(quarantine_examples[q["reason"]]) < 2:
            quarantine_examples[q["reason"]].append(q["record"])

    report = {
        "run_id": run_id, "generated_at": utc_now(), "core_papers": n,
        "completeness_pct": completeness, "by_year": by_year, "distributions": distributions,
        "coverage_gaps": {k: {"count": len(v), "examples": v[:5]} for k, v in gaps.items()},
        "entities": _entity_quality(db), "graph": _graph_quality(db),
        "duplicates": {
            "same_doi_groups": [[r["key"] for r in g] for g in doi_dups],
            "same_title_groups": [[{"key": r["key"], "year": r["year"], "doi": r["doi"]} for r in g]
                                  for g in title_dups[:25]],
            "same_title_group_count": len(title_dups),
            "near_duplicate_pairs": near_rows, "near_duplicate_pair_count": len(near),
            "near_duplicate_threshold": NEAR_DUP_THRESHOLD},
        "embeddings": emb,
        "retrieval_check": {"mean_precision_at_5": round(statistics.fmean([r["precision_at_k"] for r in retrieval]), 3)
                            if retrieval else None, "queries": retrieval},
        "quarantine": {"transform": tr.get("quarantine", {}), "validate": vr.get("quarantined", {}),
                       "examples": dict(quarantine_examples)},
    }
    write_json(rdir / "quality_report.json", report)
    (rdir / "quality_report.md").write_text(render_markdown(report), encoding="utf-8")
    log.info("Quality report written to %s", rdir / "quality_report.md")
    return report


def render_markdown(r: dict) -> str:
    L = [f"# Data-quality report — {r['run_id']}", "", f"Generated {r['generated_at']} · "
         f"{r['core_papers']} active core papers", ""]
    L += ["## 1. Field completeness (core papers)", "", "| field | % present |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in r["completeness_pct"].items()]
    L += ["", "| year | papers | abstract % | DOI % | median references |", "|---|---|---|---|---|"]
    L += [f"| {y} | {v['papers']} | {v['abstract_pct']} | {v['doi_pct']} | {v['median_refs']} |"
          for y, v in r["by_year"].items()]
    L += ["", "## 2. Relationship coverage per paper", "", "| measure | min | median | mean | p90 | max |",
          "|---|---|---|---|---|---|"]
    for k, d in r["distributions"].items():
        if d.get("n"):
            L.append(f"| {k} | {d['min']} | {d['median']} | {d['mean']} | {d['p90']} | {d['max']} |")
    L += [""] + [f"- {k.replace('_', ' ')}: {v['count']} papers {('(e.g. ' + ', '.join(v['examples']) + ')') if v['examples'] else ''}"
                 for k, v in r["coverage_gaps"].items()]
    e = r["entities"]
    L += ["", "## 3. Entity quality", "",
          f"- Authors: {e['authors']['n']} (missing name: {e['authors']['no_name']}, "
          f"with ORCID: {pct(e['authors']['orcid'], e['authors']['n'])}%)",
          f"- Institutions: {e['institutions']['n']} (missing name: {e['institutions']['no_name']}, "
          f"with country: {pct(e['institutions']['country'], e['institutions']['n'])}%, "
          f"with type: {pct(e['institutions']['typed'], e['institutions']['n'])}%)",
          f"- Sources: {e['sources']['n']} (missing name: {e['sources']['no_name']}, "
          f"with type: {pct(e['sources']['typed'], e['sources']['n'])}%, "
          f"with ISSN-L: {pct(e['sources']['issn'], e['sources']['n'])}%)",
          "- Top institution countries: " + ", ".join(f"{c['country']} ({c['institutions']})"
                                                     for c in e["top_institution_countries"])]
    g = r["graph"]
    total_c = g["citations_to_core"] + g["citations_to_stubs"]
    L += ["", "## 4. Graph integrity and coverage", ""]
    L += [f"- {k.replace('_', ' ')}: {v}" for k, v in g["orphans"].items()]
    L += [f"- Citation edges to core papers: {g['citations_to_core']} ({pct(g['citations_to_core'], total_c)}%), "
          f"to external stubs: {g['citations_to_stubs']}", "",
          "Most-cited papers within the corpus:", "", "| paper | year | cited in corpus | OpenAlex cited_by |",
          "|---|---|---|---|"]
    L += [f"| {t['key']} {(t['title'] or '')[:70]} | {t['year']} | {t['cited_in_corpus']} | {t['cited_by_count_openalex']} |"
          for t in g["top_cited_within_corpus"]]
    d = r["duplicates"]
    L += ["", "## 5. Duplicate detection", "",
          f"- Same DOI: {len(d['same_doi_groups'])} groups",
          f"- Same normalized title: {d['same_title_group_count']} groups",
          f"- Near-identical embeddings (cosine ≥ {d['near_duplicate_threshold']}): {d['near_duplicate_pair_count']} pairs", ""]
    if d["same_title_groups"]:
        L += ["| same-title group | years | DOIs |", "|---|---|---|"]
        L += [f"| {', '.join(x['key'] for x in grp)} | {', '.join(str(x['year']) for x in grp)} | "
              f"{', '.join(str(x['doi'] or '—') for x in grp)} |" for grp in d["same_title_groups"][:15]]
    if d["near_duplicate_pairs"]:
        L += ["", "| pair | similarity | same title? | titles |", "|---|---|---|---|"]
        L += [f"| {p['a']} / {p['b']} | {p['similarity']} | {'yes' if p['same_normalized_title'] else 'no'} | "
              f"{(p['title_a'] or '')[:45]} / {(p['title_b'] or '')[:45]} |" for p in d["near_duplicate_pairs"][:15]]
    em = r["embeddings"]
    L += ["", "## 6. Embeddings and retrieval check", "",
          f"- Papers with vectors: {em.get('papers_with_vectors')}, dimension {em.get('dimension')}, "
          f"L2 norm range {em.get('norm_min')}–{em.get('norm_max')}",
          f"- Mean precision@5 over {len(r['retrieval_check']['queries'])} fixed queries: "
          f"{r['retrieval_check']['mean_precision_at_5']}", "", "| query | precision@5 | top result |", "|---|---|---|"]
    L += [f"| {q['query']} | {q['precision_at_k']} | {(q['top'][0]['title'] or '')[:60]} ({q['top'][0]['score']}) |"
          for q in r["retrieval_check"]["queries"]]
    L += ["", "## 7. Quarantine", ""]
    L += [f"- transform · {k}: {v}" for k, v in r["quarantine"]["transform"].items()]
    L += [f"- validate · {k}: {v}" for k, v in r["quarantine"]["validate"].items()]
    if not r["quarantine"]["transform"] and not r["quarantine"]["validate"]:
        L.append("- nothing quarantined")
    return "\n".join(L) + "\n"
