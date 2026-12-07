"""Command line entry point:  python -m etl.cli <command> [options]"""
from __future__ import annotations

import argparse
import json
import logging
import sys

from .common import data_dir, latest_run_id, load_config, load_env, new_run_id, read_json


def main(argv: list[str] | None = None) -> int:
    load_env()
    ap = argparse.ArgumentParser(prog="etl", description="ResearchGraph OpenAlex ETL")
    ap.add_argument("--config", default=None)
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("list-topics", help="write candidate AI/ML topic IDs for team review")
    t.add_argument("--subfield", action="append", default=None,
                   help="OpenAlex subfield id (1702 = Artificial Intelligence); repeatable")
    sub.add_parser("setup-db", help="create database, collections, indexes, graph, read-only user")
    for name in ("extract", "run"):
        p = sub.add_parser(name, help="extract only" if name == "extract" else "extract → verify, all steps")
        p.add_argument("--run-id", default=None, help="resume an interrupted run")
        p.add_argument("--limit", type=int, default=None, help="override core_work_limit (pilot: 100)")
        p.add_argument("--skip-load", action="store_true", help="(run) stop after embed")
    r = sub.add_parser("refresh", help="re-fetch tracked works of a previous run, then transform → verify")
    r.add_argument("--from-run", default=None, help="run whose manifest lists tracked IDs (default latest)")
    for name in ("transform", "validate", "embed", "load", "verify"):
        p = sub.add_parser(name)
        p.add_argument("--run-id", default=None, help="default: latest run")
    qp = sub.add_parser("quality", help="data-quality report on the loaded database")
    qp.add_argument("--run-id", default=None, help="run whose reports to include (default: latest)")
    sub.add_parser("vector-index", help="create the papers.embedding vector index")
    sub.add_parser("backup", help="arangodump snapshot (keeps last 3)")
    sub.add_parser("status", help="show latest run reports")

    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config(a.config)

    from . import embed, extract, load, transform, validate, verify

    def rid() -> str:
        r = getattr(a, "run_id", None) or latest_run_id(cfg)
        if not r:
            sys.exit("No runs yet; run `extract` first.")
        return r

    if a.cmd == "list-topics":
        out = data_dir(cfg) / "topic_candidates.csv"
        n = extract.list_topics(cfg, a.subfield or ["1702"], out)
        print(f"Wrote {n} candidate topics to {out}. Mark the `include` column, review as a team, "
              f"then copy accepted topic_id values into config.yaml corpus.topic_ids.")
    elif a.cmd == "setup-db":
        load.setup_db(cfg)
    elif a.cmd in ("extract", "run", "refresh"):
        if a.cmd == "refresh":
            src = a.from_run or latest_run_id(cfg)
            run_id = new_run_id()
            extract.run_extract(cfg, run_id, from_manifest_run=src)
        else:
            run_id = a.run_id or new_run_id()
            extract.run_extract(cfg, run_id, limit_override=a.limit)
        print(f"run_id = {run_id}")
        if a.cmd == "extract":
            return 0
        transform.run_transform(cfg, run_id)
        rep = validate.run_validate(cfg, run_id)
        if not rep["passed"]:
            sys.exit(f"Validation failed: {rep.get('failure')}. See quarantine.jsonl")
        embed.run_embed(cfg, run_id)
        if getattr(a, "skip_load", False):
            return 0
        load.setup_db(cfg)
        load.run_load(cfg, run_id)
        v = verify.run_verify(cfg, run_id)
        print(json.dumps({k: v[k] for k in ("passed", "spotcheck_mismatches")}, indent=2))
    elif a.cmd == "transform":
        print(json.dumps(transform.run_transform(cfg, rid()), indent=2))
    elif a.cmd == "validate":
        print(json.dumps(validate.run_validate(cfg, rid()), indent=2))
    elif a.cmd == "embed":
        print(json.dumps(embed.run_embed(cfg, rid()), indent=2))
    elif a.cmd == "load":
        print(json.dumps(load.run_load(cfg, rid()), indent=2))
    elif a.cmd == "verify":
        print(json.dumps(verify.run_verify(cfg, rid()), indent=2, default=str))
    elif a.cmd == "quality":
        from . import quality
        r = rid()
        rep = quality.run_quality(cfg, r)
        from .common import run_dir
        print(f"Wrote {run_dir(cfg, r) / 'quality_report.md'}")
        print(json.dumps({"core_papers": rep["core_papers"], "completeness_pct": rep["completeness_pct"],
                          "same_doi_groups": len(rep["duplicates"]["same_doi_groups"]),
                          "same_title_groups": rep["duplicates"]["same_title_group_count"],
                          "near_duplicate_pairs": rep["duplicates"]["near_duplicate_pair_count"],
                          "mean_precision_at_5": rep["retrieval_check"]["mean_precision_at_5"]}, indent=2))
    elif a.cmd == "vector-index":
        print(load.ensure_vector_index(cfg, load.get_db()))
    elif a.cmd == "backup":
        print(f"Snapshot written to {load.backup(cfg)}")
    elif a.cmd == "status":
        r = rid()
        from .common import run_dir
        d = run_dir(cfg, r)
        for f in ("manifest.json", "transform_report.json", "validate_report.json",
                  "embed_report.json", "load_report.json", "verify_report.json"):
            rep = read_json(d / f)
            if rep:
                rep.pop("core_ids", None)
                print(f"== {f}\n{json.dumps(rep, indent=2, default=str)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
