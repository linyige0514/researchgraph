"""Institution paper counts over AFFILIATED_WITH (authors -> institutions).

Counting rule (docs/DATA_CONTRACT.md): an institution's paper count is the number of DISTINCT
evidence_paper_id values, restricted to active core papers. Counting edges would double-count
papers with several authors from the same institution. AFFILIATED_WITH is an observation from
one paper, not current employment.
"""
from __future__ import annotations

from etl.common import parse_openalex_id
from shared.db import aql

MAX_ROWS = 100

_PAPER_FILTER = """
    LET p = DOCUMENT(CONCAT("papers/", aff.evidence_paper_id))
    FILTER p != null AND p.is_external == false AND p.is_active == true
    FILTER @year_from == null OR p.publication_year >= @year_from
    FILTER @year_to == null OR p.publication_year <= @year_to
"""

TOP_INSTITUTIONS_AQL = """
FOR aff IN AFFILIATED_WITH
""" + _PAPER_FILTER + """
    COLLECT inst = aff._to
        AGGREGATE paper_count = COUNT_DISTINCT(aff.evidence_paper_id),
                  author_count = COUNT_DISTINCT(aff._from)
    SORT paper_count DESC, inst ASC
    LIMIT @limit
    LET i = DOCUMENT(inst)
    RETURN {
        institution_id: i._key, display_name: i.display_name,
        country_code: i.country_code, openalex_id: i.openalex_id,
        paper_count: paper_count, author_count: author_count
    }
"""

ONE_INSTITUTION_AQL = """
FOR aff IN AFFILIATED_WITH
    FILTER aff._to == @inst_handle
""" + _PAPER_FILTER + """
    COLLECT AGGREGATE paper_count = COUNT_DISTINCT(aff.evidence_paper_id),
                      author_count = COUNT_DISTINCT(aff._from)
    RETURN {paper_count: paper_count, author_count: author_count}
"""


def _years(year_from, year_to):
    yf = int(year_from) if year_from is not None else None
    yt = int(year_to) if year_to is not None else None
    if yf is not None and yt is not None and yf > yt:
        yf, yt = yt, yf
    return yf, yt


def get_top_institutions(limit: int = 20, year_from: int | None = None,
                         year_to: int | None = None) -> list:
    """Institutions ranked by distinct active core papers (optionally within a year range)."""
    yf, yt = _years(year_from, year_to)
    return aql(TOP_INSTITUTIONS_AQL, limit=max(1, min(int(limit), MAX_ROWS)),
               year_from=yf, year_to=yt)


def get_institution_paper_count(institution_id: str, year_from: int | None = None,
                                year_to: int | None = None):
    """Distinct active core papers and authors observed at one institution, or None if invalid."""
    key = parse_openalex_id(institution_id, "I")
    if not key:
        return None
    yf, yt = _years(year_from, year_to)
    rows = aql(ONE_INSTITUTION_AQL, inst_handle=f"institutions/{key}", year_from=yf, year_to=yt)
    counts = rows[0] if rows else {"paper_count": 0, "author_count": 0}
    return {"institution_id": key, **counts}
