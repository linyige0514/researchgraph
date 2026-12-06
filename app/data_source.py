"""Read-only adapter over Member 2 and Member 3.

Plug-in point for the UI and the agent. Pages import the wrappers in this
module, not ``queries`` or ``graph`` directly. If a teammate changes a
function signature, update the live import below and the matching wrapper.
Do not add AQL here.

``RESEARCHGRAPH_DATA_SOURCE`` (or ``config.yaml`` ``app.data_source``):

- ``live`` — call the teammate functions; surface database errors
- ``mock`` — return the labeled sample corpus and do not open ArangoDB
- ``auto`` — call the teammate functions, and if the database is unreachable
  return the sample corpus with notice MOCK DATA

An empty live result stays empty. A missing embedding key is reported; it
does not silently switch that call to sample scores.
"""
from __future__ import annotations

import os
import socket
import time
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlparse

from etl.common import load_config
from graph.citations import DIRECTIONS, SCOPES
from graph.citations import explore_citations as explore_citations_live
from graph.collaborators import find_collaborators as find_collaborators_live
from graph.institutions import get_institution_paper_count as get_institution_paper_count_live
from graph.institutions import get_top_institutions as get_top_institutions_live
from queries.entities import get_author_details as get_author_details_live
from queries.entities import get_institution_details as get_institution_details_live
from queries.papers import get_paper_details as get_paper_details_live
from queries.papers import get_publication_trends as get_publication_trends_live
from queries.papers import search_papers as search_papers_live
from queries.semantic import semantic_search as semantic_search_live

from app import mock_data

DATA_SOURCE_ENV = "RESEARCHGRAPH_DATA_SOURCE"
MODES = ("auto", "live", "mock")
MOCK_NOTICE = "MOCK DATA"
_PROBE_TTL_SECONDS = 15.0
_probe_cache: tuple[float, bool] | None = None


class DataSourceError(RuntimeError):
    """The live database or an upstream component failed and mock mode is off."""


@dataclass(frozen=True)
class Result:
    source: str
    data: Any
    error: str | None = None

    @property
    def is_mock(self) -> bool:
        return self.source == "mock"

    @property
    def label(self) -> str:
        return MOCK_NOTICE if self.is_mock else ""


def clear_probe_cache() -> None:
    global _probe_cache
    _probe_cache = None


def get_mode() -> str:
    """Env overrides ``config.yaml``. Unknown values fall through to auto."""
    raw = os.getenv(DATA_SOURCE_ENV, "").strip().lower()
    if raw in MODES:
        return raw
    try:
        configured = str((load_config().get("app") or {}).get("data_source", "auto")).strip().lower()
    except Exception:
        configured = "auto"
    return configured if configured in MODES else "auto"


def database_reachable(timeout: float = 1.5) -> bool:
    """True when a TCP connection to ``ARANGO_URL`` succeeds. Cached briefly."""
    global _probe_cache
    now = time.monotonic()
    if _probe_cache is not None and now - _probe_cache[0] < _PROBE_TTL_SECONDS:
        return _probe_cache[1]
    url = os.getenv("ARANGO_URL", "http://localhost:8529")
    parsed = urlparse(url)
    host = parsed.hostname or "localhost"
    port = parsed.port or (443 if parsed.scheme == "https" else 8529)
    ok = False
    try:
        with socket.create_connection((host, port), timeout=timeout):
            ok = True
    except OSError:
        ok = False
    _probe_cache = (now, ok)
    return ok


def _is_db_error(exc: BaseException) -> bool:
    module = type(exc).__module__
    name = type(exc).__name__
    if "arango" in module or name in {"ConnectionError", "TimeoutError", "OSError"}:
        return True
    text = str(exc).lower()
    return "connection" in text or "failed to establish" in text or "8529" in text


def _call(live: Callable, sample: Callable, *args, **kwargs) -> Result:
    mode = get_mode()
    if mode == "mock":
        return Result("mock", sample(*args, **kwargs))
    if not database_reachable():
        if mode == "live":
            raise DataSourceError(
                "ArangoDB is not reachable at ARANGO_URL. Start it with "
                "`docker compose up -d`, or set RESEARCHGRAPH_DATA_SOURCE=mock.")
        return Result("mock", sample(*args, **kwargs), error="ArangoDB is not reachable")
    try:
        return Result("live", live(*args, **kwargs))
    except ValueError:
        raise
    except Exception as exc:
        if mode == "auto" and _is_db_error(exc):
            return Result("mock", sample(*args, **kwargs), error=f"{type(exc).__name__}: {exc}")
        raise DataSourceError(f"{type(exc).__name__}: {exc}") from exc


def preferred_source() -> str:
    """What the next read will use, without running a query."""
    mode = get_mode()
    if mode == "mock":
        return "mock"
    if mode == "live":
        return "live"
    return "mock" if not database_reachable() else "live"


def banner_text() -> str:
    if get_mode() == "mock":
        return ("MOCK DATA — mock mode is on (RESEARCHGRAPH_DATA_SOURCE=mock). "
                "Figures are the sample corpus, not the live database.")
    return ("MOCK DATA — ArangoDB is unavailable, so the sample corpus is shown "
            "instead of live results.")


def search_papers(keyword: str, limit: int = 20) -> Result:
    return _call(search_papers_live, mock_data.search_papers, keyword, limit=limit)


def get_paper_details(paper_id: str) -> Result:
    return _call(get_paper_details_live, mock_data.get_paper_details, paper_id)


def get_publication_trends() -> Result:
    return _call(get_publication_trends_live, mock_data.get_publication_trends)


def get_author_details(author_id: str) -> Result:
    return _call(get_author_details_live, mock_data.get_author_details, author_id)


def get_institution_details(institution_id: str) -> Result:
    return _call(get_institution_details_live, mock_data.get_institution_details, institution_id)


def semantic_incompatibility() -> str | None:
    """Why Member 2's semantic search cannot query this corpus, or None if it can.

    ``queries/semantic.py`` hardcodes OpenAI ``text-embedding-3-small`` at 1536
    dimensions. Member 1's ETL stores ``papers.embedding`` from ``config.yaml``.
    Calling the live function against MiniLM vectors either asks OpenAI for a
    1536-d query or returns no rows, because the AQL filters on that model and
    length. This check does not call OpenAI and does not substitute sample scores.
    """
    try:
        embedding = load_config().get("embedding") or {}
    except Exception:
        return None
    provider = str(embedding.get("provider") or "openai").strip().lower()
    model = str(embedding.get("model") or "")
    try:
        dimension = int(embedding.get("dimension") or 0)
    except (TypeError, ValueError):
        dimension = 0
    if provider == "openai" and model == "text-embedding-3-small" and dimension == 1536:
        return None
    return (
        "Semantic search is unavailable with this corpus. "
        f"config.yaml stores {model or 'an unspecified model'} "
        f"({provider}, {dimension}-d) on papers.embedding. "
        "queries/semantic.py still embeds the query with OpenAI "
        "text-embedding-3-small (1536-d) and keeps only papers with that "
        "embedding_model and length. Keyword search, trends, and the graph "
        "pages still work. This is not an OPENAI_API_KEY problem. "
        "Member 2 needs to embed the query with embedding.provider from "
        "config.yaml (sentence-transformers, L2-normalized, when provider is local)."
    )


def semantic_search(query: str, limit: int = 10) -> Result:
    if get_mode() != "mock":
        reason = semantic_incompatibility()
        if reason:
            raise DataSourceError(reason)
    return _call(semantic_search_live, mock_data.semantic_search, query, limit=limit)


def find_collaborators(author_id: str, limit: int = 20) -> Result:
    return _call(find_collaborators_live, mock_data.find_collaborators, author_id, limit=limit)


def explore_citations(paper_id: str, depth: int = 1, direction: str = "both",
                      scope: str = "core") -> Result:
    if direction not in DIRECTIONS:
        raise ValueError(f"direction must be one of {DIRECTIONS}")
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {SCOPES}")
    return _call(explore_citations_live, mock_data.explore_citations,
                 paper_id, depth=depth, direction=direction, scope=scope)


def get_top_institutions(limit: int = 20, year_from: int | None = None,
                         year_to: int | None = None) -> Result:
    return _call(get_top_institutions_live, mock_data.get_top_institutions,
                 limit=limit, year_from=year_from, year_to=year_to)


def get_institution_paper_count(institution_id: str, year_from: int | None = None,
                                year_to: int | None = None) -> Result:
    return _call(get_institution_paper_count_live, mock_data.get_institution_paper_count,
                 institution_id, year_from=year_from, year_to=year_to)
