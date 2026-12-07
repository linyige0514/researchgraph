# ResearchGraph

Academic literature analytics platform for AI/ML research, built on OpenAlex and ArangoDB
(document + graph model), with a Streamlit front end and a LangChain research assistant.
Group 6: Linyi Ge, Ruoqi Kang, Xiao Liu, Xinchen Zu.

## Repository layout and owners

| Folder | What it is | Owner | Status |
|---|---|---|---|
| `etl/` | OpenAlex extraction, cleaning, embeddings, loading, refresh | Linyi (Member 1) | implemented, tests pass |
| `queries/` | Document collections, entity queries, semantic search, vector index config | Xiao (Member 2) | function stubs |
| `graph/` | Graph traversals and the agent's Python tools (see `docs/GRAPH.md`) | Ruoqi (Member 3) | implemented, tests pass |
| `app/` | Streamlit pages and LangChain agent | Xinchen (Member 4) | implemented |
| `shared/db.py` | Read-only database connection used by queries, graph and app | shared | ready |
| `docs/` | P1 plan, P2 design, P3/P4 work plan, data contract, ETL guide | shared | |
| `tests/` | Unit tests (run in GitHub Actions on every push) | everyone | |

Start with **`docs/DATA_CONTRACT.md`**: collection names, IDs, fields, edge directions and
counting rules every module must follow. The function stubs in `queries/` and `graph/` already
carry the inputs and return shapes from the P2 tool table.

## Getting started (everyone)

```bash
git clone <repo-url> && cd researchgraph
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                 # fill in your keys/passwords
docker compose up -d                                 # local ArangoDB 3.12 with vector indexes
python -m etl.cli setup-db                           # collections, indexes, graph, read-only user
```

Get data:
- **Build it yourself:** `python -m etl.cli run --limit 100` (pilot) or `python -m etl.cli run` (full).
  Requires `config.yaml → corpus.topic_ids` to be filled in; see `docs/ETL.md`.
- **Or restore a snapshot** Linyi shares: `arangorestore --input-directory <snapshot>`
  (snapshots are made with `python -m etl.cli backup` and are not committed to git).

Check it works (Python 3.12, venv, `pip install -r requirements.txt`, `cp .env.example .env`):

```bash
RESEARCHGRAPH_DATA_SOURCE=mock streamlit run app/streamlit_app.py
# shared ArangoDB: set ARANGO_URL, ARANGO_DB, ARANGO_APP_USER, ARANGO_APP_PASSWORD in .env, then
RESEARCHGRAPH_DATA_SOURCE=live streamlit run app/streamlit_app.py
```

Switching sample and live data is those environment variables only. The research assistant reads `OPENAI_API_KEY` from the environment. See `docs/MEMBER4_HANDOFF.md`.

Run the tests: `python -m unittest discover -s tests -t . -v`

## Shared rules (from P2)

- App, queries and agent use the **read-only** DB account (`shared/db.py`); only the ETL writes.
- Core-corpus filter: `p.is_external == false AND p.is_active == true`.
- Limits: 20 papers per search, 100 graph nodes, citation depth ≤ 2, ≤ 5 tool calls per chat turn.
- Always use AQL bind variables, never string-format user input into queries.
- The agent calls only the tools in `graph/tools.py`; it never runs model-generated AQL.

See `CONTRIBUTING.md` for the branch and pull-request workflow.
