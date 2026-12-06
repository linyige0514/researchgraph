"""Co-author analysis over WROTE edges (authors -> papers).

Counting rule (docs/DATA_CONTRACT.md): coauthor strength = number of DISTINCT shared
active core papers. There is no COAUTHOR collection; it is derived at query time.
"""
from __future__ import annotations

from etl.common import parse_openalex_id
from queries.entities import get_author_details
from shared.db import aql

MAX_COLLABORATORS = 100  # P2 graph limit: 100 nodes

CORE_PAPER_COUNT_AQL = """
FOR p IN 1..1 OUTBOUND @author_handle WROTE
    FILTER p.is_external == false AND p.is_active == true
    COLLECT WITH COUNT INTO n
    RETURN n
"""

COLLABORATORS_AQL = """
FOR p IN 1..1 OUTBOUND @author_handle WROTE
    FILTER p.is_external == false AND p.is_active == true
    FOR co IN 1..1 INBOUND p WROTE
        FILTER co._key != @author_key
        COLLECT coauthor_key = co._key
            AGGREGATE shared_paper_count = COUNT_DISTINCT(p._key),
                      paper_keys = SORTED_UNIQUE(p._key)
        SORT shared_paper_count DESC, coauthor_key ASC
        LIMIT @limit
        LET c = DOCUMENT("authors", coauthor_key)
        RETURN {
            author_id: coauthor_key, display_name: c.display_name,
            openalex_id: c.openalex_id, shared_paper_count: shared_paper_count,
            example_paper_ids: SLICE(paper_keys, 0, 5)
        }
"""


def _query_core_paper_count(author_key: str) -> int:
    rows = aql(CORE_PAPER_COUNT_AQL, author_handle=f"authors/{author_key}")
    return rows[0] if rows else 0


def _query_collaborators(author_key: str, limit: int) -> list:
    return aql(COLLABORATORS_AQL, author_handle=f"authors/{author_key}",
               author_key=author_key, limit=limit)


def find_collaborators(author_id: str, limit: int = 20) -> dict:
    """Return an author's co-authors ranked by distinct shared active core papers.

    author_id: OpenAlex author key such as "A123" (a full https://openalex.org/A123 URL also works).
    Result: {author, core_paper_count, collaborators: [...], notices: [...]}.
    """
    key = parse_openalex_id(author_id, "A")
    if not key:
        return {"author": None, "core_paper_count": 0, "collaborators": [],
                "notices": [f"'{author_id}' is not a valid OpenAlex author ID (expected A + digits)."]}
    limit = max(1, min(int(limit), MAX_COLLABORATORS))

    author = get_author_details(key)
    if author is None:
        return {"author": None, "core_paper_count": 0, "collaborators": [],
                "notices": [f"Author {key} is not in the loaded corpus."]}

    n_core = _query_core_paper_count(key)
    rows = _query_collaborators(key, limit) if n_core else []
    notices = []
    if n_core == 0:
        notices.append(f"{key} has no active core papers in the loaded corpus.")
    elif not rows:
        notices.append(f"{key} has no co-authors on active core papers in the loaded corpus.")
    elif len(rows) == limit:
        notices.append(f"Showing the top {limit} collaborators; more may exist.")
    return {"author": author, "core_paper_count": n_core, "collaborators": rows,
            "notices": notices}
