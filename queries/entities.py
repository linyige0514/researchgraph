"""Read-only lookups for author and institution profiles."""

from shared.db import aql


def get_author_details(author_id: str):
    """Return an author profile or None."""
    rows = aql("""
    FOR a IN authors
        FILTER a._key == @author_id
        LIMIT 1
        RETURN {
            author_id: a._key, display_name: a.display_name,
            openalex_id: a.openalex_id, orcid: a.orcid
        }
    """, author_id=author_id)
    return rows[0] if rows else None


def get_institution_details(institution_id: str):
    """Return an institution profile or None."""
    rows = aql("""
    FOR i IN institutions
        FILTER i._key == @institution_id
        LIMIT 1
        RETURN {
            institution_id: i._key, display_name: i.display_name,
            country_code: i.country_code, institution_type: i.institution_type,
            openalex_id: i.openalex_id
        }
    """, institution_id=institution_id)
    return rows[0] if rows else None
