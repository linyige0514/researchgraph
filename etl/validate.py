"""Validate normalized records before load. Invalid rows go to quarantine with a reason."""
from __future__ import annotations

import logging
import re

from .common import (DOC_COLLECTIONS, EDGE_COLLECTIONS, EDGE_UNIQUE_FIELDS, append_jsonl,
                     read_jsonl, run_dir, write_json, write_jsonl)

log = logging.getLogger(__name__)

KEY_PATTERNS = {
    "papers": re.compile(r"^W\d+$"),
    "authors": re.compile(r"^A\d+$"),
    "institutions": re.compile(r"^I\d+$"),
    "topics": re.compile(r"^T\d+$"),
    "sources": re.compile(r"^S\d+$"),
}
COMMON_REQUIRED = {"_key": str, "openalex_id": str, "ingested_at": str, "last_seen_run_id": str}
NULLABLE_TYPES = {
    "papers": {"title": str, "publication_year": int, "publication_date": str, "doi": str,
               "abstract_text": str, "cited_by_count": int, "work_type": str,
               "embedding_model": str, "embedding_text_hash": str, "embedding_updated_at": str},
    "authors": {"display_name": str, "orcid": str},
    "institutions": {"display_name": str, "country_code": str, "institution_type": str},
    "topics": {"display_name": str, "subfield_id": str, "field_id": str, "domain_id": str},
    "sources": {"display_name": str, "source_type": str, "issn_l": str},
}
PAPER_BOOLS = ["is_external", "is_stub", "is_active"]


def _type_ok(v, t) -> bool:
    if v is None:
        return True
    if t is int:
        return isinstance(v, int) and not isinstance(v, bool)
    return isinstance(v, t)


def validate_doc(coll: str, d: dict) -> str | None:
    for f, t in COMMON_REQUIRED.items():
        if not isinstance(d.get(f), t) or not d.get(f):
            return f"missing_required_{f}"
    if not KEY_PATTERNS[coll].match(d["_key"]):
        return "invalid_key_format"
    if not d["openalex_id"].endswith("/" + d["_key"]):
        return "openalex_id_key_mismatch"
    for f, t in NULLABLE_TYPES[coll].items():
        if not _type_ok(d.get(f), t):
            return f"bad_type_{f}"
    if coll == "papers":
        for f in PAPER_BOOLS:
            if not isinstance(d.get(f), bool):
                return f"bad_type_{f}"
        if d["is_stub"] and not d["is_external"]:
            return "stub_must_be_external"
        emb = d.get("embedding")
        if emb is not None and not (isinstance(emb, list) and all(isinstance(x, (int, float)) for x in emb)):
            return "bad_type_embedding"
    return None


def run_validate(cfg: dict, run_id: str) -> dict:
    rdir = run_dir(cfg, run_id)
    norm, outdir = rdir / "normalized", rdir / "validated"
    qpath = rdir / "quarantine.jsonl"
    report: dict = {"run_id": run_id, "documents": {}, "edges": {}, "quarantined": {}, "passed": True}

    def q(reason: str, coll: str, rec: dict):
        report["quarantined"][reason] = report["quarantined"].get(reason, 0) + 1
        append_jsonl(qpath, {"reason": reason, "stage": "validate", "collection": coll,
                             "run_id": run_id, "record": rec})

    valid_handles: set[str] = set()
    for coll in DOC_COLLECTIONS:
        rows, seen = [], set()
        src = list(read_jsonl(norm / f"{coll}.jsonl"))
        for d in src:
            err = validate_doc(coll, d)
            if not err and d["_key"] in seen:
                err = "duplicate_key"
            if err:
                q(err, coll, d)
                continue
            seen.add(d["_key"])
            rows.append(d)
            valid_handles.add(f"{coll}/{d['_key']}")
        write_jsonl(outdir / f"{coll}.jsonl", rows)
        report["documents"][coll] = {"input": len(src), "valid": len(rows)}

    for name, (fcoll, tcoll) in EDGE_COLLECTIONS.items():
        rows, seen_keys, seen_tuples = [], set(), set()
        src = list(read_jsonl(norm / f"{name}.jsonl"))
        for e in src:
            err = None
            frm, to = e.get("_from", ""), e.get("_to", "")
            if not (isinstance(e.get("_key"), str) and frm and to):
                err = "missing_edge_fields"
            elif not frm.startswith(fcoll + "/") or not to.startswith(tcoll + "/"):
                err = "wrong_endpoint_collection"
            elif frm not in valid_handles or to not in valid_handles:
                err = "dangling_endpoint"
            elif name == "CITES" and frm == to:
                err = "self_edge"
            else:
                tup = tuple(e.get(f) for f in EDGE_UNIQUE_FIELDS[name])
                if tup in seen_tuples:
                    err = "duplicate_edge_tuple"  # also enforces PUBLISHED_IN 0..1 per paper
                elif e["_key"] in seen_keys:
                    err = "duplicate_edge_key"
                else:
                    seen_tuples.add(tup)
                    seen_keys.add(e["_key"])
            if name == "AFFILIATED_WITH" and not err and not e.get("evidence_paper_id"):
                err = "missing_evidence_paper_id"
            if err:
                q(err, name, e)
                continue
            rows.append(e)
        write_jsonl(outdir / f"{name}.jsonl", rows)
        report["edges"][name] = {"input": len(src), "valid": len(rows)}

    core = [d for d in read_jsonl(outdir / "papers.jsonl") if not d["is_external"]]
    report["core_papers_valid"] = len(core)
    # Fail the run if a meaningful share of core papers was rejected
    in_core = sum(1 for d in read_jsonl(norm / "papers.jsonl") if not d.get("is_external"))
    if in_core and len(core) / in_core < 0.98:
        report["passed"] = False
        report["failure"] = "more than 2% of core papers failed validation"
    write_json(rdir / "validate_report.json", report)
    log.info("Validate: %s", {k: v["valid"] for k, v in {**report["documents"], **report["edges"]}.items()})
    return report
