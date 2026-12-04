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

1. Follow the repository README and ETL guide to start ArangoDB and load the project corpus. Set the read-only database credentials and your authorized `OPENAI_API_KEY` in your local `.env`.
2. Load the corpus with embeddings enabled using the existing ETL. Semantic retrieval expects active core papers with `text-embedding-3-small` embeddings of dimension 1536. Keyword search, profiles, and trends do not require OpenAI.
3. Call the functions from Streamlit or wrap them as approved agent tools. If semantic retrieval returns no rows, report that no results are available; if the API or database raises an error, handle it separately. Do not silently substitute an invented answer.

\`\`\`python
from queries.papers import get_paper_details, search_papers
from queries.semantic import semantic_search

results = search_papers("graph neural networks")
details = get_paper_details(results[0]["paper_id"]) if results else None
matches = semantic_search("learning from how papers cite each other", limit=3)
\`\`\`

## Vector index status

The default semantic function uses exact cosine scoring on valid vectors in `papers`. It scans the eligible vectors and works without the demo collection or a vector index. Evaluate an indexed team path once the corpus and index design are agreed.

The indexed path was demonstrated locally on three fixture papers in `paper_vectors_demo`: the query above ranked W100 first (0.4676). The main `papers` index attempt failed with `Expecting type Array`; the precise cause was not confirmed. Do not assume that index exists on the shared database.

To reproduce the optional demo index, use a local ArangoDB instance with vector indexing enabled. Copy the three fixture records' `_key`, `title`, and valid `embedding` fields into `paper_vectors_demo`, then create a vector index on `embedding` with cosine metric, dimension 1536, `nLists=1`, and `defaultNProbe=1`. Ensure the app account can read that collection. Call `semantic_search(query, limit=3, demo_index=True)`. The demo collection is a snapshot, so do not use it with the team corpus.

Never commit `.env`, credentials, data dumps, or the virtual environment.
