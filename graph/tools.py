"""The agent's approved tools (P2 tool table). The agent calls ONLY these; it never runs
model-generated AQL. Every tool is read-only and goes through shared.db with bind variables.

Framework-neutral: `call_tool(name, args)` for any agent loop, `langchain_tools()` for LangChain.
`ToolBudget` enforces the P2 limit of 5 tool calls per chat turn.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from graph.citations import explore_citations as _explore_citations
from graph.collaborators import find_collaborators as _find_collaborators
from queries.papers import get_paper_details as _get_paper_details
from queries.papers import get_publication_trends as _get_publication_trends
from queries.papers import search_papers as _search_papers
from queries.semantic import semantic_search as _semantic_search

MAX_TOOL_CALLS_PER_TURN = 5


# Thin wrappers with plain, typed signatures so agent frameworks can build argument schemas.
def search_papers(keyword: str, limit: int = 20) -> list:
    return _search_papers(keyword, limit)


def semantic_search_papers(query: str, limit: int = 10) -> list:
    return _semantic_search(query, limit)


def get_paper_details(paper_id: str):
    return _get_paper_details(paper_id)


def find_collaborators(author_id: str, limit: int = 20) -> dict:
    return _find_collaborators(author_id, limit)


def explore_citations(paper_id: str, depth: int = 1, direction: str = "both",
                      scope: str = "core") -> dict:
    return _explore_citations(paper_id, depth=depth, direction=direction, scope=scope)


def get_publication_trends() -> list:
    return _get_publication_trends()


@dataclass(frozen=True)
class ToolSpec:
    name: str
    func: Callable
    description: str


TOOLS: dict[str, ToolSpec] = {t.name: t for t in [
    ToolSpec("search_papers", search_papers,
             "Keyword search over titles of active core papers. Args: keyword, limit (<=20). "
             "Returns paper summaries with paper_id, title, year, OpenAlex URL and DOI."),
    ToolSpec("semantic_search_papers", semantic_search_papers,
             "Meaning-based search over paper title+abstract embeddings. Args: query, limit (<=20). "
             "Returns papers with a cosine similarity `score` (not a confidence)."),
    ToolSpec("get_paper_details", get_paper_details,
             "Full record of one paper by OpenAlex key such as W123, including the abstract. "
             "Returns null if the paper is not loaded."),
    ToolSpec("find_collaborators", find_collaborators,
             "Co-authors of one author (key such as A123), ranked by number of distinct shared "
             "core papers. Args: author_id, limit."),
    ToolSpec("explore_citations", explore_citations,
             "Citation neighbourhood of one paper (key such as W123). Args: paper_id, depth (1-2), "
             "direction ('references' = papers it cites, 'cited_by', 'both'), scope ('core' or "
             "'all'). Returns nodes and edges (source cites target) plus notices about limits."),
    ToolSpec("get_publication_trends", get_publication_trends,
             "Number of active core papers per publication year. No arguments."),
]}


class ToolBudgetExceeded(RuntimeError):
    pass


class ToolBudget:
    """Counts tool calls in one chat turn; create a new one for each user message."""

    def __init__(self, limit: int = MAX_TOOL_CALLS_PER_TURN):
        self.limit, self.used = limit, 0

    def spend(self) -> None:
        if self.used >= self.limit:
            raise ToolBudgetExceeded(f"Tool-call limit of {self.limit} per turn reached.")
        self.used += 1


def call_tool(name: str, args: dict | None = None, budget: ToolBudget | None = None) -> dict:
    """Run one approved tool. Never raises: returns {"ok": True, "tool", "data"} or
    {"ok": False, "tool", "error"} so the agent can report failures instead of inventing answers."""
    spec = TOOLS.get(name)
    if spec is None:
        return {"ok": False, "tool": name, "error": f"Unknown tool '{name}'. Allowed: {sorted(TOOLS)}"}
    try:
        if budget is not None:
            budget.spend()
        return {"ok": True, "tool": name, "data": spec.func(**(args or {}))}
    except ToolBudgetExceeded as e:
        return {"ok": False, "tool": name, "error": str(e)}
    except (TypeError, ValueError) as e:
        return {"ok": False, "tool": name, "error": f"Invalid arguments: {e}"}
    except Exception as e:  # database or API failure: report it, do not substitute an answer
        return {"ok": False, "tool": name, "error": f"{type(e).__name__}: {e}"}


def langchain_tools(budget: ToolBudget | None = None) -> list:
    """The six tools as LangChain StructuredTools (imported lazily; CI does not install LangChain)."""
    from langchain_core.tools import StructuredTool

    def make(spec: ToolSpec):
        def run(**kwargs):
            return call_tool(spec.name, kwargs, budget)
        return StructuredTool.from_function(func=_with_signature(run, spec.func),
                                            name=spec.name, description=spec.description)

    return [make(s) for s in TOOLS.values()]


def _with_signature(run: Callable, original: Callable) -> Callable:
    """Give the budgeted wrapper the original tool's signature so LangChain infers its schema."""
    import functools
    import inspect

    @functools.wraps(original)
    def wrapper(*args, **kwargs):
        bound = inspect.signature(original).bind(*args, **kwargs)
        return run(**bound.arguments)
    return wrapper
