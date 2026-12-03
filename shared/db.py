"""Shared ArangoDB connections. App, queries, and agent tools use the READ-ONLY account.
Only the ETL (etl/load.py) writes to the database."""
from __future__ import annotations

import os
from functools import lru_cache

from etl.common import load_env

load_env()

CORE_FILTER = "p.is_external == false AND p.is_active == true"  # see docs/DATA_CONTRACT.md


@lru_cache(maxsize=1)
def get_read_db():
    from arango import ArangoClient
    client = ArangoClient(hosts=os.getenv("ARANGO_URL", "http://localhost:8529"))
    return client.db(os.getenv("ARANGO_DB", "researchgraph"),
                     username=os.getenv("ARANGO_APP_USER"),
                     password=os.getenv("ARANGO_APP_PASSWORD", ""))


def aql(query: str, **bind_vars) -> list:
    """Run a read-only AQL query with bind variables (never string-format user input)."""
    return list(get_read_db().aql.execute(query, bind_vars=bind_vars))
