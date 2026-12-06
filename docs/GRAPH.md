# ResearchGraph graph module (Member 3: Ruoqi)

Graph traversals over the named graph `research_graph` and the agent's approved tools.
Everything is read-only, uses the app account through `shared/db.py`, and passes user input only
as AQL bind variables. Field names, edge directions and counting rules follow `docs/DATA_CONTRACT.md`.

## Division of work with the ETL

`etl/load.py setup-db` (Linyi) already creates the 5 edge collections, their unique tuple indexes,
the deterministic SHA-1 edge keys and the named graph, and `etl/validate.py` / `etl/verify.py`
already check dangling edges, self-citations and PUBLISHED_IN cardinality. The graph module builds
on that schema and does not create or write anything.

## Functions

| Import | Function | Result |
|---|---|---|
| `graph.collaborators` | `find_collaborators(author_id, limit=20)` | `{author, core_paper_count, collaborators, notices}` |
| `graph.citations` | `explore_citations(paper_id, depth=1, direction="both", scope="core")` | `{paper_id, found, nodes, edges, truncated, notices, ...}` |
| `graph.institutions` | `get_top_institutions(limit=20, year_from=None, year_to=None)` | rows with `paper_count`, `author_count` |
| `graph.institutions` | `get_institution_paper_count(institution_id, year_from=None, year_to=None)` | `{institution_id, paper_count, author_count}` or `None` |

Rules implemented:
- **Collaborators**: strength = distinct shared active core papers (`COUNT_DISTINCT`), so an
  author listed twice on one paper still counts once. Up to 5 `example_paper_ids` as evidence.
- **Citations**: edges always point citing → cited (`{"source", "target", "type": "CITES"}`).
  `direction`: `references` (papers it cites), `cited_by`, or `both`. Depth ≤ 2 and ≤ 100 nodes;
  going over either adds a notice. Paths stop at stubs. `scope="core"` hides non-core papers
  and says how many were hidden; `scope="all"` shows them with `is_core` / `is_stub` flags.
  Every node carries `openalex_id` and `doi` for evidence links.
- **Institutions**: paper count = distinct `evidence_paper_id`, active core papers only, not the
  number of AFFILIATED_WITH edges.

## Agent tools (`graph/tools.py`)

The six P2 tools: `search_papers`, `semantic_search_papers`, `get_paper_details` (Member 2),
`find_collaborators`, `explore_citations` (Member 3), `get_publication_trends`.

```python
from graph.tools import ToolBudget, call_tool, langchain_tools

budget = ToolBudget()                      # one per user message: max 5 tool calls
call_tool("explore_citations", {"paper_id": "W100", "depth": 2}, budget)
# -> {"ok": True, "tool": ..., "data": ...} or {"ok": False, "tool": ..., "error": ...}

tools = langchain_tools(budget)            # StructuredTools for the LangChain agent (Member 4)
```

`call_tool` refuses unknown tool names and never raises, so the agent can report a failure
instead of inventing an answer.

## Checking against the database

```bash
python -m unittest discover -s tests -t . -v   # offline tests in tests/test_graph.py
python -m graph.demo                            # runs the AQL on the loaded DB (picks an author and paper)
python -m graph.demo --author A123 --paper W456 --depth 2

# Without team data: load the shared fixture into a separate local DB, then query it
python -m tests.load_fixture_db
python -m graph.demo --db researchgraph_fixture
```

On the fixture database the demo should show: A1's collaborator A2 with 1 shared paper; W100's
citation neighbourhood W200 and W400 (stub W999 hidden in core scope); I10 with 2 papers and
2 authors, I20 with 1 paper.

The offline tests run the shared fixture through the real ETL and check the known answers
(A1–A2 share 1 paper; I10 has 2 distinct papers from 3 edges; W400 → W100 → W200 at depth 2;
stub W999 is a boundary). `graph.demo` is the check that the AQL runs on the live database.
