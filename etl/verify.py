"""Post-load verification against the live database, plus a 20-record spot check."""
from __future__ import annotations

import logging

from .common import EDGE_COLLECTIONS, parse_openalex_id, read_json, read_jsonl, run_dir, write_json
from .transform import reconstruct_abstract

log = logging.getLogger(__name__)


def _one(db, q: str, **bind):
    return next(iter(db.aql.execute(q, bind_vars=bind)), None)


def run_verify(cfg: dict, run_id: str, db=None) -> dict:
    from .load import get_db
    db = db or get_db(write=True)
    rdir = run_dir(cfg, run_id)
    manifest = read_json(rdir / "manifest.json", {})
    dim, model = int(cfg["embedding"]["dimension"]), cfg["embedding"]["model"]
    checks: dict = {}

    for e in EDGE_COLLECTIONS:
        checks[f"dangling_{e}"] = _one(db, f"""
            FOR x IN {e} FILTER DOCUMENT(x._from) == null OR DOCUMENT(x._to) == null
            COLLECT WITH COUNT INTO n RETURN n""") or 0
    checks["papers_with_multiple_primary_sources"] = _one(db, """
        FOR x IN PUBLISHED_IN COLLECT f = x._from WITH COUNT INTO n FILTER n > 1
        COLLECT WITH COUNT INTO m RETURN m""") or 0
    checks["self_citations"] = _one(db, """
        FOR x IN CITES FILTER x._from == x._to COLLECT WITH COUNT INTO n RETURN n""") or 0
    checks["stub_marked_core"] = _one(db, """
        FOR p IN papers FILTER p.is_stub == true AND p.is_external == false
        COLLECT WITH COUNT INTO n RETURN n""") or 0
    checks["bad_embeddings"] = _one(db, """
        FOR p IN papers FILTER p.embedding != null
          AND (LENGTH(p.embedding) != @dim OR p.embedding_model != @model)
        COLLECT WITH COUNT INTO n RETURN n""", dim=dim, model=model) or 0

    db_by_year = {str(r["year"]): r["n"] for r in db.aql.execute("""
        FOR p IN papers FILTER p.is_external == false AND p.is_active == true
        COLLECT year = p.publication_year WITH COUNT INTO n RETURN {year, n}""")}
    checks["core_counts_by_year_db"] = db_by_year
    checks["core_counts_by_year_manifest"] = manifest.get("counts_by_year")
    checks["trend_counts_match_manifest"] = db_by_year == manifest.get("counts_by_year")

    zero_checks = [k for k in checks if (k.startswith("dangling_") or k in
                   ("papers_with_multiple_primary_sources", "self_citations",
                    "stub_marked_core", "bad_embeddings"))]
    checks["passed"] = all(checks[k] == 0 for k in zero_checks) and checks["trend_counts_match_manifest"]

    checks["spotcheck_mismatches"] = spot_check(db, rdir)
    write_json(rdir / "verify_report.json", checks)
    log.info("Verify passed=%s", checks["passed"])
    return checks


def spot_check(db, rdir, n: int = 20) -> int:
    """Compare n deterministic core records in the DB with their saved API responses."""
    works = sorted(read_jsonl(rdir / "works_core.jsonl"),
                   key=lambda w: int(parse_openalex_id(w["id"])[1:]))
    if not works:
        return 0
    step = max(1, len(works) // n)
    sample = works[::step][:n]
    lines = ["# Spot check: DB vs raw OpenAlex response", "",
             "| paper | field | raw | db | ok |", "|---|---|---|---|---|"]
    mismatches = 0
    for w in sample:
        k = parse_openalex_id(w["id"])
        d = db.collection("papers").get(k) or {}
        refs = {parse_openalex_id(r) for r in w.get("referenced_works") or []} - {k, None}
        authors = {parse_openalex_id((a.get("author") or {}).get("id")) for a in w.get("authorships") or []} - {None}
        topics = {parse_openalex_id(t.get("id")) for t in w.get("topics") or []} - {None}
        out_cites = _one(db, "FOR v IN 1 OUTBOUND @h CITES COLLECT WITH COUNT INTO n RETURN n", h=f"papers/{k}")
        n_auth = _one(db, "FOR v IN 1 INBOUND @h WROTE COLLECT WITH COUNT INTO n RETURN n", h=f"papers/{k}")
        n_top = _one(db, "FOR v IN 1 OUTBOUND @h HAS_TOPIC COLLECT WITH COUNT INTO n RETURN n", h=f"papers/{k}")
        pairs = [
            ("title", " ".join((w.get("title") or "").split()) or None, d.get("title")),
            ("publication_year", w.get("publication_year"), d.get("publication_year")),
            ("doi", w.get("doi"), d.get("doi")),
            ("has_abstract", reconstruct_abstract(w.get("abstract_inverted_index")) is not None,
             d.get("abstract_text") is not None),
            ("cites_out", len(refs), out_cites),
            ("authors", len(authors), n_auth),
            ("topics", len(topics), n_top),
        ]
        for field, a, b in pairs:
            ok = a == b
            mismatches += 0 if ok else 1
            lines.append(f"| {k} | {field} | {str(a)[:60]} | {str(b)[:60]} | {'✅' if ok else '❌'} |")
    (rdir / "spotcheck.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return mismatches
