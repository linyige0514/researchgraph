"""Citation exploration over CITES (citing paper -> cited paper).

P2 limits: depth <= 2, at most 100 nodes. Citation paths stop at stubs (external referenced works
whose own references are not loaded), so "no path" means no path in the loaded graph.
Nodes and edges are returned separately so the app can draw them and the agent can cite them.
"""
from __future__ import annotations

from etl.common import parse_openalex_id
from shared.db import aql

MAX_DEPTH = 2
MAX_NODES = 100
DIRECTIONS = ("references", "cited_by", "both")  # references = papers this paper cites
SCOPES = ("core", "all")                          # core = active core corpus only

NODE_FIELDS = ["_key", "openalex_id", "title", "publication_year", "doi", "cited_by_count",
               "is_external", "is_stub", "is_active"]

ROOT_AQL = """
FOR p IN papers
    FILTER p._key == @key
    LIMIT 1
    RETURN KEEP(p, @fields)
"""

# The traversal direction cannot be a bind variable, so there is one fixed query per direction.
# User input only ever reaches the database through @handles.
_LEVEL_AQL = """
FOR h IN @handles
    FOR v, e IN 1..1 {direction} h CITES
        FILTER v != null
        RETURN {{from: e._from, to: e._to, node: KEEP(v, @fields)}}
"""
LEVEL_AQL = {
    "references": _LEVEL_AQL.format(direction="OUTBOUND"),
    "cited_by": _LEVEL_AQL.format(direction="INBOUND"),
    "both": _LEVEL_AQL.format(direction="ANY"),
}


def _fetch_root(key: str):
    rows = aql(ROOT_AQL, key=key, fields=NODE_FIELDS)
    return rows[0] if rows else None


def _fetch_level(handles: list, direction: str) -> list:
    return aql(LEVEL_AQL[direction], handles=handles, fields=NODE_FIELDS)


def _is_core(doc: dict) -> bool:
    return doc.get("is_external") is False and doc.get("is_active") is True


def _node(doc: dict, depth: int) -> dict:
    return {
        "id": doc["_key"], "title": doc.get("title"),
        "publication_year": doc.get("publication_year"), "doi": doc.get("doi"),
        "openalex_id": doc.get("openalex_id"), "cited_by_count": doc.get("cited_by_count"),
        "is_core": _is_core(doc), "is_stub": bool(doc.get("is_stub")), "depth": depth,
    }


def _short(handle: str) -> str:
    return handle.split("/", 1)[1]


def _empty(key, found, direction, scope, depth, notices):
    return {"paper_id": key, "found": found, "direction": direction, "scope": scope,
            "depth": depth, "nodes": [], "edges": [], "truncated": False, "notices": notices}


def explore_citations(paper_id: str, depth: int = 1, direction: str = "both",
                      scope: str = "core", max_nodes: int = MAX_NODES) -> dict:
    """Explore the citation neighbourhood of one paper.

    paper_id: OpenAlex work key such as "W123" (a full URL also works).
    depth: 1 or 2 (larger values are capped at 2 with a notice).
    direction: "references" (papers it cites), "cited_by" (papers citing it), or "both".
    scope: "core" keeps only active core papers; "all" also shows stubs and inactive papers.
    Edges always point citing -> cited: {"source": citing, "target": cited, "type": "CITES"}.
    """
    notices: list[str] = []
    if direction not in DIRECTIONS:
        raise ValueError(f"direction must be one of {DIRECTIONS}")
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {SCOPES}")
    depth = int(depth)
    if depth > MAX_DEPTH:
        notices.append(f"Depth {depth} requested; capped at the maximum of {MAX_DEPTH}.")
        depth = MAX_DEPTH
    depth = max(1, depth)
    max_nodes = max(1, min(int(max_nodes), MAX_NODES))

    key = parse_openalex_id(paper_id, "W")
    if not key:
        return _empty(None, False, direction, scope, depth,
                      [f"'{paper_id}' is not a valid OpenAlex work ID (expected W + digits)."])
    root = _fetch_root(key)
    if root is None:
        return _empty(key, False, direction, scope, depth,
                      [f"Paper {key} is not in the loaded graph."])
    if root.get("is_stub"):
        notices.append(f"{key} is a stub (outside the loaded corpus); only papers citing it "
                       "are loaded, not its own references.")

    nodes = {key: _node(root, 0)}
    edges: dict[tuple, dict] = {}
    hidden, stubs = set(), set()
    truncated = False
    frontier = [f"papers/{key}"]

    for level in range(1, depth + 1):
        if not frontier:
            break
        next_frontier = []
        rows = sorted(_fetch_level(frontier, direction), key=lambda r: (r["from"], r["to"]))
        for r in rows:
            doc = r["node"]
            nk = doc["_key"]
            if nk not in nodes:
                if scope == "core" and not _is_core(doc):
                    hidden.add(nk)
                    continue
                if len(nodes) >= max_nodes:
                    truncated = True
                    continue
                nodes[nk] = _node(doc, level)
                if doc.get("is_stub"):
                    stubs.add(nk)          # citation paths stop at stubs
                elif level < depth:
                    next_frontier.append(f"papers/{nk}")
            src, dst = _short(r["from"]), _short(r["to"])
            if src in nodes and dst in nodes:
                edges[(src, dst)] = {"source": src, "target": dst, "type": "CITES"}
        frontier = sorted(set(next_frontier))

    if truncated:
        notices.append(f"Result limited to {max_nodes} nodes; some citations are not shown.")
    if stubs:
        notices.append(f"{len(stubs)} paper(s) are outside the loaded corpus (stubs); "
                       "citation paths stop there.")
    if hidden:
        notices.append(f"{len(hidden)} non-core paper(s) hidden; use scope='all' to include them.")
    if not edges:
        notices.append("No citations found in the loaded graph for this paper and direction "
                       "(this does not mean none exist in OpenAlex).")
    else:
        notices.append(f"Shown up to depth {depth} (maximum {MAX_DEPTH}); more distant "
                       "citations are not included.")

    return {
        "paper_id": key, "found": True, "direction": direction, "scope": scope, "depth": depth,
        "nodes": sorted(nodes.values(), key=lambda n: (n["depth"], n["id"])),
        "edges": sorted(edges.values(), key=lambda e: (e["source"], e["target"])),
        "truncated": truncated, "notices": notices,
    }
