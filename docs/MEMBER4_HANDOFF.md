# ResearchGraph Member 4 handoff

Streamlit pages and the LangChain research assistant. Copy `app/` and `.streamlit/` into the repository root. Keep `queries/`, `graph/`, `shared/db.py`, and the ETL. The UI does not run AQL.

The preferred demo is the team's shared ArangoDB. Until that host is confirmed, use mock mode or the local fixture database. Both use the same application code.

## Pre-merge checklist

This branch was cut from fork `main` at `46e0440263dd097349afbbc0fa4b0af76c7cc405` (2026-12-06 02:41:57 -0800). Before the final merge into `linyige0514/researchgraph` `main`, check upstream for newer commits and rebase onto them:

```bash
git fetch https://github.com/linyige0514/researchgraph.git main
git log --oneline 46e0440263dd097349afbbc0fa4b0af76c7cc405..FETCH_HEAD
git rebase FETCH_HEAD
python -m unittest discover -s tests -t . -v
```

If that log lists commits, rebase `member4-streamlit-langchain` onto the new upstream `main` and re-run the tests. Do not merge while those commits are missing from this branch.

## What this adds

| Path | Role |
|---|---|
| `app/streamlit_app.py` | Entry point: `streamlit run app/streamlit_app.py` |
| `app/pages.py` | Search, paper details, trends, authors and institutions, citation network, coauthor network, chat |
| `app/data_source.py` | Adapter. This is the only place the UI calls Member 2 and Member 3 |
| `app/mock_data.py` | Labeled sample corpus (fixture papers W100, W200, W400, stub W999) |
| `app/network.py` | SVG drawings of citation and co-author results |
| `app/tools.py` | The six approved tools, routed through the adapter |
| `app/assistant.py` | LangChain tool-calling agent |
| `app/links.py` | DOI and OpenAlex links copied from tool JSON |

## Reused from teammates

| Need | Import | Member |
|---|---|---|
| Keyword search, paper details, publication trends | `queries.papers` | Xiao (Member 2) |
| Author and institution profiles | `queries.entities` | Xiao (Member 2) |
| Semantic search | `queries.semantic.semantic_search` | Xiao (Member 2) |
| Citation traversal | `graph.citations.explore_citations` | Ruoqi (Member 3) |
| Co-authors | `graph.collaborators.find_collaborators` | Ruoqi (Member 3) |
| Institution counts | `graph.institutions` | Ruoqi (Member 3) |
| Tool names, descriptions, 5-call budget | `graph.tools.TOOLS`, `ToolBudget` | Ruoqi (Member 3) |

Member 3 is already on `main` (merge of `graph/traversals-and-tools`). The adapter is still the plug-in point: if a signature changes, edit the live imports in `app/data_source.py` and the `ADAPTERS` map in `app/tools.py`. Pages and the agent do not need to change.

Paper details and the author lookup stay separate. `queries.papers.get_paper_details` is unchanged and does not return authors. The Authors page calls `queries.entities.get_author_details` with a short key such as `A1` (a full OpenAlex URL does not match, the same rule as Member 2) and then `graph.collaborators.find_collaborators` for co-authors. Confirmed by `EntityTest.test_author_lookup_is_separate_from_paper_details` and `EnvOnlySwitchTest.test_author_lookup_calls_member2_function`. This app does not add AQL to attach authors to a paper.

## Run locally

Python 3.12 (the version in `.github/workflows/tests.yml`). From the repository root:

```bash
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # fill placeholders locally; never commit .env
```

Sample corpus (no ArangoDB, no API key). The banner says MOCK DATA:

```bash
RESEARCHGRAPH_DATA_SOURCE=mock streamlit run app/streamlit_app.py
```

Shared or local ArangoDB. Put the four `ARANGO_*` values in `.env` (see the next section) and:

```bash
RESEARCHGRAPH_DATA_SOURCE=live streamlit run app/streamlit_app.py
```

`auto` is the default when the variable is unset: use ArangoDB if `ARANGO_URL` accepts a connection, otherwise the labeled sample. Chat and live semantic search also need `OPENAI_API_KEY` in the environment. `OPENAI_MODEL` is optional (default `gpt-4o-mini`).

Tests, still from the repository root, with the venv active:

```bash
python -m unittest discover -s tests -t . -v
python -m pytest tests/test_app_*.py -q
```

The app tests do not need ArangoDB or an API key. After the navigation and empty-result fixes, `python -m unittest discover -s tests -t . -v` is 90 tests and `python -m pytest tests/test_app_*.py -q` is 57 tests. GitHub Actions installs `requirements.txt` and runs the unittest command.

## Switching sample data and ArangoDB

No application code change. `streamlit run app/streamlit_app.py` is the same command in every mode. `shared/db.py` reads the connection from the environment (it loads a gitignored `.env` if that file exists). `RESEARCHGRAPH_DATA_SOURCE` overrides `config.yaml` → `app.data_source`.

| Variable | Sample (`mock`) | Shared ArangoDB (`live`) |
|---|---|---|
| `RESEARCHGRAPH_DATA_SOURCE` | `mock` | `live` |
| `ARANGO_URL` | unused | `http://<team-host>:8529` |
| `ARANGO_DB` | unused | database name, usually `researchgraph` |
| `ARANGO_APP_USER` | unused | read-only user, usually `researchgraph_app` |
| `ARANGO_APP_PASSWORD` | unused | that user's password |
| `OPENAI_API_KEY` | unset unless you want to try chat against the sample | required for chat and for live semantic search |
| `OPENAI_MODEL` | optional | optional, default `gpt-4o-mini` |

`auto` (the `config.yaml` default) uses the database when `ARANGO_URL` accepts a TCP connection and shows the labeled sample only when it does not. An empty live result stays empty. A missing embedding key on a live database is reported. Sample overlap scores are not substituted for that failure.

`.env` for the team's shared database, placeholders only:

```
ARANGO_URL=http://<team-host>:8529
ARANGO_DB=researchgraph
ARANGO_APP_USER=researchgraph_app
ARANGO_APP_PASSWORD=<password the team set in setup-db>
RESEARCHGRAPH_DATA_SOURCE=live
OPENAI_API_KEY=<your key, only for chat and semantic search>
```

Use the read-only app user (`ARANGO_APP_USER`), not `ARANGO_ETL_USER`. The ETL password stays out of the Streamlit process.

Until that host is confirmed, keep one of these:

```bash
# labeled sample, no database
RESEARCHGRAPH_DATA_SOURCE=mock streamlit run app/streamlit_app.py

# local fixture database (separate from researchgraph)
docker compose up -d
python -m tests.load_fixture_db
ARANGO_DB=researchgraph_fixture RESEARCHGRAPH_DATA_SOURCE=live streamlit run app/streamlit_app.py
```

`EnvOnlySwitchTest` in `tests/test_app_adapter.py` calls the same functions under `mock` and `live` and checks that `ARANGO_URL`, `ARANGO_DB`, `ARANGO_APP_USER`, and `ARANGO_APP_PASSWORD` are what `shared.db.get_read_db` connects with.

The sample matches the known fixture answers in `docs/GRAPH.md`: A1 collaborates with A2 on W100; W400 cites W100, which cites W200; I10 has 2 distinct papers.

## Assistant rules

The agent calls only `search_papers`, `semantic_search_papers`, `get_paper_details`, `find_collaborators`, `explore_citations`, and `get_publication_trends`.

- `OPENAI_API_KEY` is read with `os.getenv` only. The app does not embed a key. `ChatOpenAI` then uses that environment variable.
- Tool budget is 5 calls per turn (`graph.tools.ToolBudget`).
- If the model does not call a tool, the reply is replaced with a refusal.
- DOI and OpenAlex URLs are copied from tool JSON into **Records retrieved**. Other URLs are removed.
- Results from the sample corpus start with MOCK DATA.
- If `OPENAI_API_KEY` is unset, chat shows that message and does not call a model.
- If every tool call in a turn returns no rows, null, or an empty graph, the reply is the fixed sentence "No matching records were found in the database." The model's text is discarded. `app/tools.py` also sets `records` to that fact on an empty payload.
- After a non-empty turn, titles, personal names, four-digit years, DOIs, and OpenAlex ids that are not in that turn's tool JSON are removed. A system-prompt rule says the same thing.

## Review fixes

**Navigation.** "Open paper details" and "Open coauthor network" used to assign `nav`, `paper_id`, or `coauthor_id` after those widgets existed, which raises `StreamlitAPIException`. The buttons now only set pending keys (`app/navigation.py`). `apply_pending_navigation` copies them onto the widget keys at the start of the next run, before the sidebar radio and the id inputs. AppTest clicks each button, goes back, and clicks again: `test_open_paper_details_navigates_without_session_error` and `test_open_coauthor_network_navigates_without_session_error`.

**Empty assistant results.** A fake model that invents a paper, author, year, DOI, and OpenAlex id is ignored when every tool returned `data: []`. Mixed evidence keeps only strings that appear in the tool JSON. Non-empty evidence still cites the real DOI, year, and OpenAlex URL. Tests: `test_empty_tools_drop_a_fabricated_answer`, `test_mixed_results_keep_only_grounded_claims`, `test_nonempty_results_keep_a_cited_answer`, `test_empty_tool_payload_is_labeled`.

```python
from app.tools import call_tool
from app.assistant import answer

rows = call_tool("search_papers", {"keyword": "graph"})
# rows["notice"] == "MOCK DATA" when the sample corpus is in use
# answer("What cites W100?") needs OPENAI_API_KEY in the environment
```

## Remaining to test against real ArangoDB and a real LLM

Offline tests already cover the sample corpus, the env switch, empty live results (patched), semantic errors that must not fall back to sample scores, grounding, the 5-call budget, and a headless pass over every page. The checks below need the shared database or a real `OPENAI_API_KEY`. Set `.env` as in the live column above, then run each step from the repository root with the venv active.

1. **Connection.** `python -c "from shared.db import aql; print(aql('RETURN 1'))"` prints `[1]`. A failure here is fixed in `.env`, not in `app/`.
2. **Home, live counts.** `RESEARCHGRAPH_DATA_SOURCE=live streamlit run app/streamlit_app.py`. Home must not show MOCK DATA. "Active core papers" must equal `python -c "from queries.papers import get_publication_trends; print(sum(r['count'] for r in get_publication_trends()))"`.
3. **Paper search.** On Paper search, keyword mode, search a word you know is in a loaded title. The table must match `python -c "from queries.papers import search_papers; print(search_papers('YOUR_WORD'))"`, including DOI and OpenAlex URLs.
4. **Empty search.** Search a string that cannot match, such as `zzzz-not-a-title`. The page says no papers matched. The result payload has `"source": "live"` and `"data": []`. It must not switch to MOCK DATA.
5. **Paper details.** Open one id from the search. Title, year, abstract, DOI, and OpenAlex must match `python -c "from queries.papers import get_paper_details; print(get_paper_details('W…'))"`. Authors are not on this page.
6. **Publication trends.** The bar chart must match `python -c "from queries.papers import get_publication_trends; print(get_publication_trends())"`.
7. **Author lookup.** `python -m graph.demo` and copy an author id. On Authors and institutions, load that id. Name, OpenAlex, ORCID, core paper count, and the co-author table must match `python -c "from graph.collaborators import find_collaborators; from queries.entities import get_author_details; print(get_author_details('A…')); print(find_collaborators('A…'))"`.
8. **Institution.** Load an id from `python -c "from graph.institutions import get_top_institutions; print(get_top_institutions(limit=5))"`. Paper count and author count must match `get_institution_paper_count` for the same id. The top-institutions chart must match that list.
9. **Citation network.** From `python -m graph.demo`, take the paper id. On Citation network, depth 2, direction `references`, scope `core`, then repeat with `cited_by`. Nodes and edges must match `python -c "from graph.citations import explore_citations; print(explore_citations('W…', depth=2, direction='references'))"`. The drawing's arrows point citing paper to cited paper.
10. **Coauthor network.** Same author id as step 7. The drawing and table must match `find_collaborators` (distinct shared core papers, not raw edge counts).
11. **Semantic search, after Member 2 updates `queries/semantic.py`.** Until then, Paper search → Semantic on a live MiniLM corpus shows "Semantic search is unavailable with this corpus" and does not call OpenAI or show MOCK DATA scores. Keyword search still works. After the proposed change in the compatibility section, a short phrase must match `python -c "from queries.semantic import semantic_search; print(semantic_search('YOUR PHRASE', limit=5))"`.
12. **Size.** Repeat search, trends, and a depth-2 citation on the loaded corpus (up to `config.yaml` `core_work_limit`, 3000). Note any page that is too slow to use. This check does not change code.
13. **Chat, real key, live database.** `OPENAI_API_KEY` set and `RESEARCHGRAPH_DATA_SOURCE=live`. Ask "How many active core papers were published in each year?" The tool result must be `get_publication_trends`, and the counts under Records retrieved must match the trends page. Ask for one paper id from that corpus. Every DOI and OpenAlex URL in the reply must be a URL from the tool JSON. Ask for a nonsense title. The reply must say nothing was retrieved, not a paper from general knowledge.
14. **Tool budget on a live turn.** Ask one question that needs several lookups (a paper, its citations, and an author). The sixth tool call returns the limit error from `graph.tools.ToolBudget` ("Tool-call limit of 5 per turn reached") instead of another query.
15. **Live errors stay live.** With `RESEARCHGRAPH_DATA_SOURCE=live`, set `ARANGO_URL` to a closed port and restart. Home shows the connection error and does not show MOCK DATA. Set `RESEARCHGRAPH_DATA_SOURCE=auto` and restart: the banner says MOCK DATA and that ArangoDB is unavailable. Restore `ARANGO_URL` and `live` when finished.
16. **Fixture cross-check (optional, no shared host).** `docker compose up -d`, `python -m tests.load_fixture_db`, then `python -m graph.demo --db researchgraph_fixture`. With `ARANGO_DB=researchgraph_fixture` and `RESEARCHGRAPH_DATA_SOURCE=live`, the citation page for W400 at depth 2 shows W100 and W200, and the author page for A1 shows A2 with one shared paper.

## Not done here

- Docker was not available in the environment that added this branch, so the live fixture load and the shared database were not executed here.
- Chat was not run against a live model. The missing-key path and the grounding checks are tested offline.
- Member 2's `queries/semantic.py` still embeds queries with OpenAI `text-embedding-3-small` (1536). The app refuses that call on a MiniLM corpus instead of crashing or inventing scores. The vector index in `config.yaml` stays disabled (`arango.vector_index.enabled: false`).
- `docs/ETL.md` still describes `text-embedding-3-small`. The code path that actually runs is `config.yaml` → `etl/embed.py` (`provider: local`). That doc update belongs to Member 1.

## Embedding compatibility (MiniLM vs semantic search)

Member 1 stores L2-normalized 384-d vectors from `sentence-transformers/all-MiniLM-L6-v2` on `papers.embedding` (`etl/embed.py` `local_embedder`, `normalize_embeddings=True`; `config.yaml` `embedding.dimension: 384`; `docs/DATA_CONTRACT.md`). The optional ArangoDB vector index, when enabled, uses field `embedding`, metric `cosine`, and that same dimension (`etl/load.py` `ensure_vector_index`). It is off in the pilot.

Member 2's `queries/semantic.py` still hardcodes `MODEL = "text-embedding-3-small"` and `DIMENSION = 1536`, builds the query with `OpenAI().embeddings.create`, and filters `p.embedding_model == @model` and `LENGTH(p.embedding) == @dimension`. Those filters match nothing in a MiniLM corpus. Cosine is the right metric only when the query vector is the same model and normalization. The app (`app/data_source.py` `semantic_incompatibility`) detects this and raises a clear `DataSourceError` before calling Member 2, so Streamlit and the assistant do not crash and do not fall back to sample scores. Keyword search does not use embeddings.

Proposed change, owner Xiao (Member 2), file `queries/semantic.py` only. Not applied on this branch:

```python
"""Semantic retrieval over the embeddings stored by the ETL."""
from etl.common import load_config
from shared.db import aql

def _settings():
    ec = load_config()["embedding"]
    return ec.get("provider", "openai"), ec["model"], int(ec["dimension"])

def _query_vector(text, provider, model, dimension):
    if provider == "local":
        from sentence_transformers import SentenceTransformer
        encoder = SentenceTransformer(model)
        row = encoder.encode([text], normalize_embeddings=True, show_progress_bar=False)[0]
        vector = [float(x) for x in row]
    elif provider == "openai":
        from openai import OpenAI
        response = OpenAI(timeout=20.0, max_retries=0).embeddings.create(model=model, input=text)
        vector = list(response.data[0].embedding)
    else:
        raise ValueError(f"Unknown embedding.provider {provider!r}")
    if len(vector) != dimension:
        raise ValueError("Unexpected query embedding dimension.")
    return vector

def semantic_search(query, limit=10, *, demo_index=False):
    query = query.strip()
    if not query:
        return []
    limit = max(1, min(limit, 20))
    provider, model, dimension = _settings()
    vector = _query_vector(query, provider, model, dimension)
    # Keep the existing AQL. Bind model and dimension from _settings(), not the old constants.
```

Also update `docs/MEMBER2_HANDOFF.md` (still says 1536 and `text-embedding-3-small`). Same owner.

## Load the OpenAlex pilot on macOS (Apple Silicon)

These steps assume Docker Desktop is already running and the repo's `docker-compose.yml` ArangoDB container is already up (`localhost:8529`). They do not start a second database. Run them in zsh from the repository root. Do not commit `.env`.

```zsh
# 1. Tooling. Homebrew Python 3.12, then a virtualenv.
brew install python@3.12
cd /path/to/researchgraph
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

`requirements.txt` includes `sentence-transformers>=3.0`, which installs PyTorch. On Apple Silicon, pip's default macOS wheel is the one to use. The first embedding run downloads `sentence-transformers/all-MiniLM-L6-v2` from Hugging Face into the local cache. That download needs network once. ETL embeddings do not need `OPENAI_API_KEY`.

```zsh
# 2. Confirm the existing ArangoDB is the compose service.
docker compose ps
# arangodb should be Up, port 8529->8529.
# If it is not running, start the existing project (does not create a new volume):
#   docker compose up -d
open http://localhost:8529
```

```zsh
# 3. .env. ARANGO_ETL_PASSWORD must be the root password this container
# was already created with (compose sets ARANGO_ROOT_PASSWORD from that
# variable only on first create). Use the read-only app user for Streamlit.
cp .env.example .env
```

Edit `.env` (placeholders shown; use your real local passwords, never commit the file):

```
OPENALEX_MAILTO=your_email@northeastern.edu
OPENALEX_API_KEY=
OPENAI_API_KEY=
ARANGO_URL=http://localhost:8529
ARANGO_DB=researchgraph
ARANGO_ETL_USER=root
ARANGO_ETL_PASSWORD=<existing root password>
ARANGO_APP_USER=researchgraph_app
ARANGO_APP_PASSWORD=<choose a local app password>
RESEARCHGRAPH_DATA_SOURCE=live
OPENAI_MODEL=gpt-4o-mini
```

`OPENAI_API_KEY` is only for the chat page. Leave it empty to load data and to use keyword search, trends, and the graph.

If this database already holds 1536-d OpenAI vectors from an earlier run, point `ARANGO_DB` at a new name such as `researchgraph_minilm` before `setup-db`. MiniLM vectors are 384-d and must not share an index built for 1536.

```zsh
# 4. Database, collections, indexes, named graph, read-only user.
# setup-db creates database ARANGO_DB if missing, document collections
# papers, authors, institutions, topics, sources, edge collections
# WROTE, CITES, AFFILIATED_WITH, HAS_TOPIC, PUBLISHED_IN,
# a persistent unique index on openalex_id, the papers filter index
# (is_external, is_active, publication_year), unique edge indexes,
# and named graph research_graph. The vector index stays off
# (config.yaml arango.vector_index.enabled is false).
python -m etl.cli setup-db
```

```zsh
# 5. Pilot load. config.yaml already lists the eight topic IDs
# (T10181, T10028, T10320, T10462, T11689, T11307, T12026, T11273),
# dates 2021-01-01 through 2025-12-31, and embedding.provider local.
# --limit 100 is the pilot (20 core papers per year). OpenAlex is the source.
python -m etl.cli run --limit 100
python -m etl.cli status
```

The first `run` downloads MiniLM, then embeds 100 core papers at dimension 384 (`papers.embedding`, `embedding_model` = `sentence-transformers/all-MiniLM-L6-v2`, L2-normalized). Crystal's pilot also stored 8086 stubs, 5573 authors, 118 institutions, 44 topics, 29 sources, and the five edge collections. `verify` should print `"passed": true`.

```zsh
# 6. Counts. In the ArangoDB web UI (http://localhost:8529), database
# researchgraph, or from the shell with the read-only user:
python - <<'PY'
from shared.db import aql
print("ping", aql("RETURN 1"))
print("core", aql("""
FOR p IN papers
  FILTER p.is_external == false AND p.is_active == true
  COLLECT WITH COUNT INTO n RETURN n
"""))
print("years", aql("""
FOR p IN papers
  FILTER p.is_external == false AND p.is_active == true
  COLLECT year = p.publication_year WITH COUNT INTO n
  SORT year RETURN {year, n}
"""))
print("vectors", aql("""
FOR p IN papers
  FILTER p.embedding_model == "sentence-transformers/all-MiniLM-L6-v2"
  AND LENGTH(p.embedding) == 384
  COLLECT WITH COUNT INTO n RETURN n
"""))
PY
```

Expect core `100`, years 2021–2025 with 20 each, and 100 vectors of length 384. In the UI, open collection `papers`, a core document, and confirm `embedding` is a 384-number array.

```zsh
# 7. App against that database. RESEARCHGRAPH_DATA_SOURCE=live is already in .env.
streamlit run app/streamlit_app.py
```

Home must not show the MOCK DATA banner. Paper search (keyword), trends, authors, institutions, and both networks read ArangoDB. Semantic mode shows the MiniLM incompatibility message and does not crash. After Member 2's `queries/semantic.py` change above, the same page returns ranked papers with DOI and OpenAlex links and still does not need `OPENAI_API_KEY`. Chat still needs `OPENAI_API_KEY` in `.env` and a restart.

