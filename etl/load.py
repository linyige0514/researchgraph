"""Load: create schema/indexes/graph, idempotent upserts, stale-edge reconciliation, vector index."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

from .common import (DOC_COLLECTIONS, EDGE_COLLECTIONS, EDGE_UNIQUE_FIELDS, data_dir,
                     read_json, read_jsonl, run_dir, utc_now, write_json)

log = logging.getLogger(__name__)

# UPSERT that never lets a missing (null) value overwrite a known one,
# except for core papers, whose fresh record is authoritative.
UPSERT_AQL = """
FOR d IN @docs
  LET nonnull = MERGE(FOR a IN ATTRIBUTES(d) FILTER d[a] != null RETURN {[a]: d[a]})
  UPSERT {_key: d._key}
  INSERT d
  UPDATE (@mode == "authoritative" ? d : (@mode == "stub" ? (OLD.is_stub == true ? nonnull : {}) : nonnull))
  IN @@coll OPTIONS {keepNull: true}
  COLLECT WITH COUNT INTO n
  RETURN n
"""

STALE_RULES = {
    # edge collection: (field to match, value is paper handle or bare key)
    "CITES": ("_from", "handle"),
    "HAS_TOPIC": ("_from", "handle"),
    "PUBLISHED_IN": ("_from", "handle"),
    "WROTE": ("_to", "handle"),
    "AFFILIATED_WITH": ("evidence_paper_id", "key"),
}


def connect(write: bool = True):
    from arango import ArangoClient
    client = ArangoClient(hosts=os.getenv("ARANGO_URL", "http://localhost:8529"))
    user = os.getenv("ARANGO_ETL_USER", "root") if write else os.getenv("ARANGO_APP_USER")
    pw = os.getenv("ARANGO_ETL_PASSWORD", "") if write else os.getenv("ARANGO_APP_PASSWORD", "")
    return client, user, pw


def get_db(write: bool = True):
    client, user, pw = connect(write)
    return client.db(os.getenv("ARANGO_DB", "researchgraph"), username=user, password=pw)


def _add_index(coll, spec: dict) -> None:
    existing = {(i.get("type"), tuple(i.get("fields", []))) for i in coll.indexes()}
    if (spec["type"], tuple(spec["fields"])) in existing:
        return
    if hasattr(coll, "add_index"):
        coll.add_index(spec)
    else:  # older python-arango
        coll.add_persistent_index(fields=spec["fields"], unique=spec.get("unique", False),
                                  sparse=spec.get("sparse", False))


def setup_db(cfg: dict) -> None:
    client, user, pw = connect(write=True)
    sys_db = client.db("_system", username=user, password=pw)
    name = os.getenv("ARANGO_DB", "researchgraph")
    if not sys_db.has_database(name):
        sys_db.create_database(name)
        log.info("Created database %s", name)
    db = client.db(name, username=user, password=pw)

    for c in DOC_COLLECTIONS:
        if not db.has_collection(c):
            db.create_collection(c)
        _add_index(db.collection(c), {"type": "persistent", "fields": ["openalex_id"], "unique": True})
    _add_index(db.collection("papers"), {"type": "persistent",
                                         "fields": ["is_external", "is_active", "publication_year"]})
    for e, fields in EDGE_UNIQUE_FIELDS.items():
        if not db.has_collection(e):
            db.create_collection(e, edge=True)
        _add_index(db.collection(e), {"type": "persistent", "fields": fields, "unique": True})
    _add_index(db.collection("AFFILIATED_WITH"), {"type": "persistent", "fields": ["evidence_paper_id"]})
    for e in EDGE_COLLECTIONS:
        _add_index(db.collection(e), {"type": "persistent", "fields": ["last_seen_run_id"]})

    gname = cfg["arango"]["graph_name"]
    if not db.has_graph(gname):
        db.create_graph(gname, edge_definitions=[
            {"edge_collection": e, "from_vertex_collections": [f], "to_vertex_collections": [t]}
            for e, (f, t) in EDGE_COLLECTIONS.items()])
        log.info("Created named graph %s", gname)

    app_user, app_pw = os.getenv("ARANGO_APP_USER"), os.getenv("ARANGO_APP_PASSWORD")
    if app_user and app_pw:
        if not sys_db.has_user(app_user):
            sys_db.create_user(app_user, app_pw)
        sys_db.update_permission(app_user, permission="ro", database=name)
        log.info("Read-only user %s has 'ro' on %s", app_user, name)
    else:
        log.warning("ARANGO_APP_USER/PASSWORD not set; read-only app account not created")


def _upsert(db, coll: str, docs: list[dict], mode: str, batch: int, state: dict,
            state_path: Path, tag: str) -> int:
    done = set(state.setdefault("batches_done", []))
    n = 0
    for i in range(0, len(docs), batch):
        bid = f"{tag}:{i // batch}"
        if bid in done:
            continue
        cur = db.aql.execute(UPSERT_AQL, bind_vars={"docs": docs[i:i + batch], "mode": mode,
                                                    "@coll": coll})
        n += next(iter(cur), 0)
        done.add(bid)
        state["batches_done"] = sorted(done)
        write_json(state_path, state)
    return n


def run_load(cfg: dict, run_id: str, db=None) -> dict:
    rdir = run_dir(cfg, run_id)
    vdir = rdir / "validated"
    vreport = read_json(rdir / "validate_report.json")
    if not vreport or not vreport.get("passed"):
        raise SystemExit("Validation did not pass for this run; fix or review quarantine before loading.")
    manifest = read_json(rdir / "manifest.json", {})
    db = db or get_db(write=True)
    batch = int(cfg["arango"].get("load_batch_size", 1000))
    state_path = rdir / "load_state.json"
    state = read_json(state_path, {})
    report = {"run_id": run_id, "started_at": utc_now(), "upserted": {}}

    emb = {e["_key"]: e for e in read_jsonl(rdir / "embeddings.jsonl")}
    papers = list(read_jsonl(vdir / "papers.jsonl"))
    core = []
    for p in papers:
        if not p["is_external"]:
            if p["_key"] in emb:
                p.update({k: v for k, v in emb[p["_key"]].items() if k != "_key"})
            core.append(p)
    stubs = [p for p in papers if p["is_external"]]

    # Documents before edges
    report["upserted"]["papers_core"] = _upsert(db, "papers", core, "authoritative", batch, state, state_path, "papers_core")
    report["upserted"]["papers_stub"] = _upsert(db, "papers", stubs, "stub", batch, state, state_path, "papers_stub")
    for c in DOC_COLLECTIONS[1:]:
        report["upserted"][c] = _upsert(db, c, list(read_jsonl(vdir / f"{c}.jsonl")), "merge", batch, state, state_path, c)
    for e in EDGE_COLLECTIONS:
        report["upserted"][e] = _upsert(db, e, list(read_jsonl(vdir / f"{e}.jsonl")), "authoritative", batch, state, state_path, e)

    # Reconcile: replacement sets are fully loaded, so now drop relations not seen in this run
    if not state.get("reconciled"):
        keys = [p["_key"] for p in core]
        handles = [f"papers/{k}" for k in keys]
        removed = {}
        for e, (field, kind) in STALE_RULES.items():
            vals = handles if kind == "handle" else keys
            cur = db.aql.execute(
                f"FOR x IN {e} FILTER x.`{field}` IN @vals AND x.last_seen_run_id != @run "
                f"REMOVE x IN {e} COLLECT WITH COUNT INTO n RETURN n",
                bind_vars={"vals": vals, "run": run_id})
            removed[e] = next(iter(cur), 0)
        report["stale_edges_removed"] = removed
        if manifest.get("mode") == "select":
            cur = db.aql.execute(
                "FOR p IN papers FILTER p.is_external == false AND p.is_active == true "
                "AND p._key NOT IN @keys UPDATE p WITH {is_active: false, last_seen_run_id: @run} "
                "IN papers COLLECT WITH COUNT INTO n RETURN n",
                bind_vars={"keys": keys, "run": run_id})
            report["deactivated_core_papers"] = next(iter(cur), 0)
        state["reconciled"] = True
        write_json(state_path, state)

    if cfg["arango"].get("vector_index", {}).get("enabled"):
        report["vector_index"] = ensure_vector_index(cfg, db)

    report["finished_at"] = utc_now()
    write_json(rdir / "load_report.json", report)
    write_json(data_dir(cfg) / "last_successful_load.json", {"run_id": run_id, **report})
    log.info("Load complete: %s", report["upserted"])
    return report


def ensure_vector_index(cfg: dict, db) -> str:
    vi, dim = cfg["arango"]["vector_index"], int(cfg["embedding"]["dimension"])
    coll = db.collection("papers")
    if any(i.get("type") == "vector" for i in coll.indexes()):
        return "exists"
    n_vectors = next(iter(db.aql.execute(
        "FOR p IN papers FILTER p.embedding != null COLLECT WITH COUNT INTO n RETURN n")), 0)
    n_lists = min(int(vi.get("n_lists", 50)), max(1, n_vectors))
    spec = {"type": "vector", "fields": ["embedding"], "name": "papers_embedding_vec",
            "params": {"metric": vi.get("metric", "cosine"), "dimension": dim,
                       "nLists": n_lists, "defaultNProbe": int(vi.get("default_n_probe", 10))}}
    # Stub papers have no embedding, so the index must skip documents without one.
    try:
        coll.add_index({**spec, "sparse": True})
    except Exception as e:
        log.error("Vector index creation failed (%s). Check that ArangoDB runs with "
                  "--experimental-vector-index (3.12.4+) and supports sparse vector indexes; "
                  "coordinate parameters with the document-model owner.", e)
        raise
    return f"created (nLists={n_lists}, vectors={n_vectors})"


def _dump_endpoint() -> str:
    url = os.getenv("ARANGO_URL", "http://localhost:8529")
    if url.startswith("https://"):
        return "ssl://" + url[len("https://"):]
    return "tcp://" + url.split("://", 1)[-1]


def backup(cfg: dict, keep: int = 3) -> Path:
    """arangodump snapshot; keeps the last `keep` snapshots."""
    if not shutil.which("arangodump"):
        raise SystemExit("arangodump not found on PATH (it ships with ArangoDB; with Docker, "
                         "run it inside the container).")
    root = data_dir(cfg) / "backups"
    out = root / utc_now().replace(":", "")
    cmd = ["arangodump", "--server.endpoint", _dump_endpoint(),
           "--server.username", os.getenv("ARANGO_ETL_USER", "root"),
           "--server.password", os.getenv("ARANGO_ETL_PASSWORD", ""),
           "--server.database", os.getenv("ARANGO_DB", "researchgraph"),
           "--output-directory", str(out)]
    subprocess.run(cmd, check=True)
    snaps = sorted(p for p in root.iterdir() if p.is_dir())
    for old in snaps[:-keep]:
        shutil.rmtree(old)
    return out
