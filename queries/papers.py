"""Paper lookup, title search, and yearly publication counts."""

from shared.db import aql


def get_paper_details(paper_id: str):
    """Return a paper by its OpenAlex short key, or None."""
    rows = aql("""
    FOR p IN papers
        FILTER p._key == @paper_id
        LIMIT 1
        RETURN {
            paper_id: p._key, openalex_id: p.openalex_id, title: p.title,
            publication_year: p.publication_year, doi: p.doi,
            abstract_text: p.abstract_text
        }
    """, paper_id=paper_id)
    return rows[0] if rows else None


def search_papers(keyword: str, limit: int = 20) -> list:
    """Search active core paper titles, ignoring case."""
    keyword = keyword.strip().lower()
    if not keyword:
        return []
    return aql("""
    FOR p IN papers
        FILTER p.is_external == false AND p.is_active == true
        FILTER IS_STRING(p.title) AND CONTAINS(LOWER(p.title), @keyword)
        SORT p.cited_by_count DESC, p._key ASC
        LIMIT @limit
        RETURN {
            paper_id: p._key, title: p.title, publication_year: p.publication_year,
            openalex_id: p.openalex_id, doi: p.doi
        }
    """, keyword=keyword, limit=max(1, min(limit, 20)))


def get_publication_trends() -> list:
    """Count active core papers by publication year."""
    return aql("""
    FOR p IN papers
        FILTER p.is_external == false AND p.is_active == true
        FILTER p.publication_year != null
        COLLECT year = p.publication_year WITH COUNT INTO count
        SORT year ASC
        RETURN {year: year, count: count}
    """)
