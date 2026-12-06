# ResearchGraph Member 4 handoff

Streamlit pages and the LangChain research assistant. Copy `app/` and `.streamlit/` into the repository root. Keep `queries/`, `graph/`, `shared/db.py`, and the ETL. The UI does not run AQL.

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

`get_paper_details` does not return authors. The author page is a separate lookup. A paper-to-authors query would be a follow-up for Member 2; this app does not add AQL for it.

## Data source switch

`RESEARCHGRAPH_DATA_SOURCE` overrides `config.yaml` → `app.data_source`.

| Value | Behavior |
|---|---|
| `auto` (default) | Call ArangoDB. If it is unreachable, show the sample corpus marked **MOCK DATA** |
| `live` | Never substitute the sample. Show the connection error |
| `mock` | Do not open ArangoDB. Every result is marked **MOCK DATA** |

An empty live result stays empty. A missing `OPENAI_API_KEY` during live semantic search is reported; sample overlap scores are not substituted for a failed embedding call.

The sample matches the known fixture answers in `docs/GRAPH.md`: A1 collaborates with A2 on W100; W400 cites W100, which cites W200; I10 has 2 distinct papers.

## Assistant rules

The agent calls only `search_papers`, `semantic_search_papers`, `get_paper_details`, `find_collaborators`, `explore_citations`, and `get_publication_trends`.

- Tool budget is 5 calls per turn (`graph.tools.ToolBudget`).
- If the model does not call a tool, the reply is replaced with a refusal.
- DOI and OpenAlex URLs are copied from tool JSON into **Records retrieved**. Other URLs are removed.
- Results from the sample corpus start with MOCK DATA.
- If `OPENAI_API_KEY` is unset, chat shows that message and does not call a model. Set `OPENAI_MODEL` to override `gpt-4o-mini`.

```python
from app.tools import call_tool
from app.assistant import answer

rows = call_tool("search_papers", {"keyword": "graph"})
# rows["notice"] == "MOCK DATA" when the sample corpus is in use
# answer("What cites W100?") needs OPENAI_API_KEY
```

## Setup

1. Follow the repository README: venv, `pip install -r requirements.txt`, `.env`, ArangoDB, ETL.
2. `cp .env.example .env` and set `ARANGO_APP_USER` / `ARANGO_APP_PASSWORD`. Add `OPENAI_API_KEY` only if you want semantic search or chat.
3. Without a database: `RESEARCHGRAPH_DATA_SOURCE=mock streamlit run app/streamlit_app.py`
4. With the fixture database: `python -m tests.load_fixture_db`, point `ARANGO_DB` at `researchgraph_fixture`, and set `RESEARCHGRAPH_DATA_SOURCE=live`.

Tests, from the repository root:

```bash
python -m unittest discover -s tests -t . -v
```

`tests/test_app_mock.py`, `tests/test_app_adapter.py`, `tests/test_app_network.py`, `tests/test_app_tools.py`, and `tests/test_app_smoke.py` cover the sample corpus, fallback, drawings, tools, and a headless pass over every page. They do not need ArangoDB or an API key. GitHub Actions installs `requirements.txt` before the same unittest command.

## Not done here

- Docker was not available in the environment that added this branch, so the live fixture load was not executed here.
- Chat was not run against a live model; the missing-key path and the grounding checks are tested offline.
- Member 2's optional vector index is unchanged. Semantic search on a live database still uses `queries.semantic.semantic_search`.
- Upstream `linyige0514/researchgraph` was not writable from this environment. Open the review PR against upstream `main` from `xinchenzu:member4-streamlit-langchain`.
