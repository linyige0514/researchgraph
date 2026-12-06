"""Approved read-only tools for the research assistant.

Names, signatures, and descriptions come from ``graph.tools.TOOLS`` (Member 3).
The bodies call ``app.data_source``, which calls Member 2 and Member 3.
The agent cannot register any other tool and cannot run AQL.
"""
from __future__ import annotations

import inspect
import json

from graph.tools import TOOLS, ToolBudget, ToolBudgetExceeded, _with_signature

from app.data_source import MOCK_NOTICE, DataSourceError
from app.data_source import explore_citations as explore_citations_result
from app.data_source import find_collaborators as find_collaborators_result
from app.data_source import get_paper_details as get_paper_details_result
from app.data_source import get_publication_trends as get_publication_trends_result
from app.data_source import search_papers as search_papers_result
from app.data_source import semantic_search as semantic_search_result

# Same six tools as graph.tools. The UI must not add to this map.
ADAPTERS = {
    "search_papers": search_papers_result,
    "semantic_search_papers": semantic_search_result,
    "get_paper_details": get_paper_details_result,
    "find_collaborators": find_collaborators_result,
    "explore_citations": explore_citations_result,
    "get_publication_trends": get_publication_trends_result,
}


def payload_is_empty(data) -> bool:
    """True when a tool payload has no paper, person, institution, or count to cite."""
    if data is None:
        return True
    if isinstance(data, list):
        return len(data) == 0
    if isinstance(data, dict):
        if not data:
            return True
        if "nodes" in data or "edges" in data:
            return not data.get("nodes") and not data.get("edges")
        if "collaborators" in data:
            return not data.get("author") and not data.get("collaborators")
        identity = ("paper_id", "title", "author_id", "institution_id", "display_name", "year", "count")
        return not any(data.get(key) not in (None, "", [], {}) for key in identity)
    return False


def call_tool(name: str, args: dict | None = None, budget: ToolBudget | None = None) -> dict:
    """Run one approved tool. Never raises. Mock results include notice MOCK DATA."""
    spec = TOOLS.get(name)
    if spec is None or name not in ADAPTERS:
        return {"ok": False, "tool": name, "error": f"Unknown tool '{name}'. Allowed: {sorted(TOOLS)}"}
    try:
        if budget is not None:
            budget.spend()
        bound = inspect.signature(spec.func).bind(**(args or {}))
        bound.apply_defaults()
        result = ADAPTERS[name](*bound.args, **bound.kwargs)
    except ToolBudgetExceeded as exc:
        return {"ok": False, "tool": name, "error": str(exc)}
    except DataSourceError as exc:
        return {"ok": False, "tool": name, "error": str(exc)}
    except (TypeError, ValueError) as exc:
        return {"ok": False, "tool": name, "error": f"Invalid arguments: {exc}"}
    except Exception as exc:
        return {"ok": False, "tool": name, "error": f"{type(exc).__name__}: {exc}"}
    payload = {"ok": True, "tool": name, "data": result.data, "source": result.source}
    if result.is_mock:
        payload["notice"] = MOCK_NOTICE
        if result.error:
            payload["mock_reason"] = result.error
    if payload_is_empty(result.data):
        payload["records"] = "no matching records found in the database"
    return payload


def langchain_tools(budget: ToolBudget | None = None) -> list:
    """The six tools as LangChain tools. LangChain is imported only when chat runs."""
    from langchain_core.tools import StructuredTool

    def make(spec):
        def run(**kwargs):
            return json.dumps(call_tool(spec.name, kwargs, budget), default=str)

        description = (spec.description + " If the JSON notice is MOCK DATA, the rows are the "
                       "labeled sample corpus, not live database records.")
        return StructuredTool.from_function(
            func=_with_signature(run, spec.func),
            name=spec.name,
            description=description,
        )

    return [make(spec) for spec in TOOLS.values()]
