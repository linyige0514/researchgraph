"""Semantic retrieval over OpenAI embeddings stored by the ETL."""

from shared.db import aql

MODEL = "text-embedding-3-small"
DIMENSION = 1536


def semantic_search(query: str, limit: int = 10, *, demo_index: bool = False) -> list:
    """Rank active core papers, or use the optional local demo vector index."""
    query = query.strip()
    if not query:
        return []
    limit = max(1, min(limit, 20))

    from openai import OpenAI

    response = OpenAI(timeout=20.0, max_retries=0).embeddings.create(
        model=MODEL,
        input=query,
    )
    vector = response.data[0].embedding
    if len(vector) != DIMENSION:
        raise ValueError("Unexpected query embedding dimension.")

    if demo_index:
        return aql("""
        FOR v IN paper_vectors_demo
            LET score = APPROX_NEAR_COSINE(v.embedding, @vector)
            SORT score DESC
            LIMIT @limit
            LET p = DOCUMENT("papers", v._key)
            RETURN {
                paper_id: v._key, title: v.title,
                publication_year: p.publication_year,
                openalex_id: p.openalex_id, doi: p.doi, score: score
            }
        """, vector=vector, limit=limit)

    return aql("""
    FOR p IN papers
        FILTER p.is_external == false AND p.is_active == true
        FILTER p.embedding_model == @model
        FILTER IS_ARRAY(p.embedding) AND LENGTH(p.embedding) == @dimension
        LET score = COSINE_SIMILARITY(p.embedding, @vector)
        FILTER score != null
        SORT score DESC, p._key ASC
        LIMIT @limit
        RETURN {
            paper_id: p._key, title: p.title, publication_year: p.publication_year,
            openalex_id: p.openalex_id, doi: p.doi, score: score
        }
    """, model=MODEL, dimension=DIMENSION, vector=vector, limit=limit)
