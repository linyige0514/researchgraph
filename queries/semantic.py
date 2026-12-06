from functools import lru_cache

from etl.common import load_config
from etl.embed import local_embedder
from shared.db import aql


@lru_cache(maxsize=1)
def _get_local_embedder(model: str):
    return local_embedder(model)


def semantic_search(query: str, limit: int = 10, *, demo_index: bool = False) -> list:
    """Rank active core papers, or query the legacy demo index."""
    query = query.strip()
    if not query:
        return []

    limit = max(1, min(limit, 20))

    if demo_index:
        from openai import OpenAI

        model = "text-embedding-3-small"
        dimension = 1536
        response = OpenAI(timeout=20.0, max_retries=0).embeddings.create(
            model=model,
            input=query,
        )
        vector = response.data[0].embedding
    else:
        config = load_config()["embedding"]
        model = config["model"]
        dimension = int(config["dimension"])
        vector = _get_local_embedder(model)([query])[0]

    if len(vector) != dimension:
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
    """, model=model, dimension=dimension, vector=vector, limit=limit)
