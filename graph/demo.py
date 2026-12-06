"""Run Member 3's graph queries against the loaded database and print the results
(for checking the AQL and for P4 screenshots).

    python -m graph.demo                      # picks a well-connected author and paper
    python -m graph.demo --author A123 --paper W456 --depth 2
    python -m graph.demo --db researchgraph_fixture   # after python -m tests.load_fixture_db
"""
from __future__ import annotations

import argparse
import json
import os

from graph.citations import explore_citations
from graph.collaborators import find_collaborators
from graph.institutions import get_top_institutions
from shared.db import aql

BUSIEST_AUTHOR_AQL = """
FOR e IN WROTE
    LET p = DOCUMENT(e._to)
    FILTER p.is_external == false AND p.is_active == true
    COLLECT a = e._from WITH COUNT INTO n
    SORT n DESC, a ASC
    LIMIT 1
    RETURN PARSE_IDENTIFIER(a).key
"""

MOST_CITED_LOADED_AQL = """
FOR e IN CITES
    LET p = DOCUMENT(e._to)
    FILTER p.is_external == false AND p.is_active == true
    COLLECT cited = e._to WITH COUNT INTO n
    SORT n DESC, cited ASC
    LIMIT 1
    RETURN PARSE_IDENTIFIER(cited).key
"""


def _show(title: str, obj) -> None:
    print(f"\n===== {title} =====")
    print(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--author", help="OpenAlex author key, e.g. A123")
    ap.add_argument("--paper", help="OpenAlex work key, e.g. W456")
    ap.add_argument("--depth", type=int, default=2)
    ap.add_argument("--direction", default="both", choices=["references", "cited_by", "both"])
    ap.add_argument("--db", help="database name (default: ARANGO_DB from .env)")
    a = ap.parse_args()
    if a.db:
        os.environ["ARANGO_DB"] = a.db  # read when the first query opens the connection
    print("Database:", os.getenv("ARANGO_DB", "researchgraph"))

    author = a.author or next(iter(aql(BUSIEST_AUTHOR_AQL)), None)
    paper = a.paper or next(iter(aql(MOST_CITED_LOADED_AQL)), None)

    if author:
        _show(f"find_collaborators('{author}')", find_collaborators(author, limit=10))
    if paper:
        res = explore_citations(paper, depth=a.depth, direction=a.direction)
        summary = {k: res[k] for k in ("paper_id", "found", "direction", "scope", "depth",
                                       "truncated", "notices")}
        summary["node_count"], summary["edge_count"] = len(res["nodes"]), len(res["edges"])
        summary["first_nodes"], summary["first_edges"] = res["nodes"][:5], res["edges"][:5]
        _show(f"explore_citations('{paper}', depth={a.depth}, direction='{a.direction}')", summary)
    _show("get_top_institutions(limit=10)", get_top_institutions(limit=10))


if __name__ == "__main__":
    main()
