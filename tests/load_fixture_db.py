"""Load the shared test fixture into a SEPARATE local database so graph queries can be run on a
real ArangoDB without OpenAlex or OpenAI keys.

    docker compose up -d
    python -m tests.load_fixture_db
    python -m graph.demo --db researchgraph_fixture

It runs the real ETL (extract with the fake OpenAlex session -> transform -> validate ->
setup-db -> load -> verify) into the database `researchgraph_fixture`, never the team database,
so fixture papers can never mix with real data. Re-running it is safe (loads are idempotent).
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

FIXTURE_DB = "researchgraph_fixture"


def main() -> None:
    from etl.common import load_env
    load_env()
    os.environ["ARANGO_DB"] = FIXTURE_DB  # override .env: always the separate fixture database

    from etl import extract, load, transform, validate, verify
    from etl.openalex import OpenAlexClient
    from tests.test_etl_pipeline import FakeSession, make_cfg

    cfg = make_cfg(Path(tempfile.mkdtemp(prefix="rg_fixture_")))
    run = "run_fixture"
    extract.run_extract(cfg, run, client=OpenAlexClient(cfg, session=FakeSession()))
    transform.run_transform(cfg, run)
    if not validate.run_validate(cfg, run)["passed"]:
        raise SystemExit("Fixture validation failed; see the quarantine file in " + str(cfg["paths"]["data_dir"]))
    load.setup_db(cfg)
    report = load.run_load(cfg, run)
    checks = verify.run_verify(cfg, run)

    print(f"\nLoaded the fixture into database '{FIXTURE_DB}':")
    print(json.dumps(report["upserted"], indent=2))
    print("verify passed:", checks["passed"])
    print(f"\nNext:  python -m graph.demo --db {FIXTURE_DB}")


if __name__ == "__main__":
    main()
