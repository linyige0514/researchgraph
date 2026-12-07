# ResearchGraph Member 2 handoff

Copy the files into the repository root, preserving the `queries/` and `docs/` paths. Keep the existing ETL and `shared/db.py`. If a teammate has already created any of these files, review and merge the changes.

## Application interface

| Import | Function | Result |
|---|---|---|
| `queries.papers` | `search_papers(keyword, limit=20)` | A list of paper summaries, at most 20 |
| `queries.papers` | `get_paper_details(paper_id)` | A paper record or `None` |
| `queries.papers` | `get_publication_trends()` | A list of `{year, count}` rows |
| `queries.entities` | `get_author_details(author_id)` | An author record or `None` |
| `queries.entities` | `get_institution_details(institution_id)` | An institution record or `None` |
| `queries.semantic` | `semantic_search(query, limit=10)` | Ranked paper summaries with a cosine `score` |

Pass short OpenAlex keys such as `W100` to detail functions. The app and agent query with the read-only database account. Paper summaries include DOI and OpenAlex URLs when available. Cosine scores are similarity values, not confidence percentages.

## Setup and integration

1. Install the project dependencies with `python -m pip install -r requirements.txt`. Follow the repository README and ETL guide to start ArangoDB and load the team corpus. In your local `.env`, point `ARANGO_URL` and `ARANGO_DB` at that database and set the read-only credentials (`ARANGO_APP_USER` and `ARANGO_APP_PASSWORD`).
2. The team corpus uses the settings in `config.yaml`: `embedding.provider: local`, `embedding.model: sentence-transformers/all-MiniLM-L6-v2`, and `embedding.dimension: 384`. The ETL stores paper vectors in `papers.embedding` and records the model in `papers.embedding_model`. Semantic search uses the same local encoder for the query. The first run may need to download the model.
3. In Streamlit or an agent tool, call `semantic_search(query, limit=10)` for the team corpus. This path does not call OpenAI or require `OPENAI_API_KEY`. Streamlit's separate chat assistant still uses its own OpenAI configuration.

```python
from queries.papers import get_paper_details, search_papers
from queries.semantic import semantic_search

results = search_papers("graph neural networks")
details = get_paper_details(results[0]["paper_id"]) if results else None
matches = semantic_search("learning from how papers cite each other", limit=3)
```

## Troubleshooting live semantic search

The default search scores active, non-external papers using exact cosine similarity. It skips records whose model or vector length does not match the configuration. It does not require a vector index.

If search returns no rows, check the database used by Streamlit and inspect the stored models and dimensions of the active core papers. Run this read-only query in that database:

```aql
FOR p IN papers
    FILTER p.is_external == false AND p.is_active == true
    COLLECT model = p.embedding_model,
            dimensions = (IS_ARRAY(p.embedding) ? LENGTH(p.embedding) : null)
        WITH COUNT INTO count
    RETURN {model, dimensions, count}
```

The team corpus should have rows for `sentence-transformers/all-MiniLM-L6-v2` with `dimensions: 384`. If none are present, verify the app's database settings and the loaded ETL data. If the expected vectors are present and the app raises an error, capture the full error and check the configuration and source file loaded by the running Streamlit process.

## Legacy vector index demo (optional)

The three-paper fixture demo uses OpenAI `text-embedding-3-small` vectors (1536 dimensions) in a separate `paper_vectors_demo` collection. This path runs only with `semantic_search(query, limit=3, demo_index=True)` and requires an `OPENAI_API_KEY`. In the original demo, the query above ranked W100 first (cosine score 0.4676).

To reproduce the demo, populate `paper_vectors_demo` with the fixture papers' `_key`, `title`, and OpenAI `embedding` values. Create a cosine vector index on `embedding` with dimension 1536, `nLists=1`, and `defaultNProbe=1`. Ensure the read-only app account can read the demo collection. Keep it separate from the team corpus.

Never commit `.env`, credentials, data dumps, or the virtual environment.
