"""Labeled sample corpus used when ArangoDB is not in use.

The records follow the known answers in ``tests/test_graph.py`` and
``docs/GRAPH.md`` for the shared fixture (core papers W100, W200, W400;
stub W999; authors A1, A2; institutions I10, I20). This is not a second
query implementation for the live database: production calls stay in
``queries/`` and ``graph/``. Every public function here is what the adapter
returns only after the result has been marked MOCK DATA.
"""
from __future__ import annotations

import re

from etl.common import parse_openalex_id
from graph.citations import DIRECTIONS, MAX_DEPTH, MAX_NODES, SCOPES
from graph.collaborators import MAX_COLLABORATORS

_CORE_KEYS = ("W100", "W200", "W400")

_PAPERS = {
    "W100": {
        "paper_id": "W100",
        "title": "Graph  Neural Networks for Citation Analysis",
        "publication_year": 2021,
        "doi": "https://doi.org/10.1/abc",
        "openalex_id": "https://openalex.org/W100",
        "abstract_text": "We study graphs and citations",
        "cited_by_count": 50,
        "is_core": True,
        "is_stub": False,
        "is_external": False,
        "is_active": True,
    },
    "W200": {
        "paper_id": "W200",
        "title": "Transformers Revisited",
        "publication_year": 2021,
        "doi": None,
        "openalex_id": "https://openalex.org/W200",
        "abstract_text": None,
        "cited_by_count": 50,
        "is_core": True,
        "is_stub": False,
        "is_external": False,
        "is_active": True,
    },
    "W400": {
        "paper_id": "W400",
        "title": "Diffusion Models Survey",
        "publication_year": 2022,
        "doi": None,
        "openalex_id": "https://openalex.org/W400",
        "abstract_text": "A survey",
        "cited_by_count": 80,
        "is_core": True,
        "is_stub": False,
        "is_external": False,
        "is_active": True,
    },
    "W999": {
        "paper_id": "W999",
        "title": None,
        "publication_year": None,
        "doi": None,
        "openalex_id": "https://openalex.org/W999",
        "abstract_text": None,
        "cited_by_count": None,
        "is_core": False,
        "is_stub": True,
        "is_external": True,
        "is_active": False,
    },
}

# Citing paper -> cited paper. Same edges as the fixture graph tests.
_CITES = (("W100", "W200"), ("W100", "W999"), ("W400", "W100"), ("W400", "W999"))

_AUTHORS = {
    "A1": {
        "author_id": "A1",
        "display_name": "Ada Lovelace",
        "openalex_id": "https://openalex.org/A1",
        "orcid": None,
    },
    "A2": {
        "author_id": "A2",
        "display_name": "Alan Turing",
        "openalex_id": "https://openalex.org/A2",
        "orcid": "https://orcid.org/0000-0001",
    },
}

# Author -> core paper keys. A2 is listed twice on W100 in the raw fixture;
# the distinct-paper count is still one shared paper.
_AUTHOR_PAPERS = {"A1": ("W100", "W200"), "A2": ("W100", "W400")}

_INSTITUTIONS = {
    "I10": {
        "institution_id": "I10",
        "display_name": "Northeastern University",
        "country_code": "US",
        "institution_type": "education",
        "openalex_id": "https://openalex.org/I10",
    },
    "I20": {
        "institution_id": "I20",
        "display_name": "MIT",
        "country_code": "US",
        "institution_type": "education",
        "openalex_id": "https://openalex.org/I20",
    },
}

# author, institution, evidence paper, publication year
_AFFILIATIONS = (
    ("A1", "I10", "W100", 2021),
    ("A2", "I10", "W100", 2021),
    ("A2", "I10", "W400", 2022),
    ("A1", "I20", "W200", 2021),
)


def _summary(paper: dict) -> dict:
    return {
        "paper_id": paper["paper_id"],
        "title": paper["title"],
        "publication_year": paper["publication_year"],
        "openalex_id": paper["openalex_id"],
        "doi": paper["doi"],
    }


def _details(paper: dict) -> dict:
    return {
        "paper_id": paper["paper_id"],
        "openalex_id": paper["openalex_id"],
        "title": paper["title"],
        "publication_year": paper["publication_year"],
        "doi": paper["doi"],
        "abstract_text": paper["abstract_text"],
    }


def search_papers(keyword: str, limit: int = 20) -> list:
    """Case-insensitive title contains, active core papers only, cap 20."""
    keyword = (keyword or "").strip().lower()
    if not keyword:
        return []
    limit = max(1, min(int(limit), 20))
    rows = [_summary(_PAPERS[key]) for key in _CORE_KEYS
            if keyword in (_PAPERS[key]["title"] or "").lower()]
    rows.sort(key=lambda row: (-_PAPERS[row["paper_id"]]["cited_by_count"], row["paper_id"]))
    return rows[:limit]


def get_paper_details(paper_id: str):
    """Exact short key, matching ``queries.papers.get_paper_details``."""
    paper = _PAPERS.get(paper_id)
    return _details(paper) if paper else None


def get_publication_trends() -> list:
    counts: dict[int, int] = {}
    for key in _CORE_KEYS:
        year = _PAPERS[key]["publication_year"]
        counts[year] = counts.get(year, 0) + 1
    return [{"year": year, "count": counts[year]} for year in sorted(counts)]


def get_author_details(author_id: str):
    author = _AUTHORS.get(author_id)
    return dict(author) if author else None


def get_institution_details(institution_id: str):
    institution = _INSTITUTIONS.get(institution_id)
    return dict(institution) if institution else None


def semantic_search(query: str, limit: int = 10) -> list:
    """Rank the sample corpus by token overlap. Does not call OpenAI.

    Scores are overlap fractions on the sample text, not embedding cosine.
    The adapter labels the whole result MOCK DATA.
    """
    query = (query or "").strip()
    if not query:
        return []
    limit = max(1, min(int(limit), 20))
    tokens = [tok for tok in re.findall(r"[a-z0-9]+", query.lower()) if len(tok) > 2]
    scored = []
    for key in _CORE_KEYS:
        paper = _PAPERS[key]
        text = f"{paper['title'] or ''} {paper['abstract_text'] or ''}".lower()
        if not tokens:
            continue
        score = sum(1 for tok in tokens if tok in text) / len(tokens)
        if score > 0:
            scored.append((score, paper))
    scored.sort(key=lambda item: (-item[0], item[1]["paper_id"]))
    rows = []
    for score, paper in scored[:limit]:
        row = _summary(paper)
        row["score"] = round(score, 4)
        rows.append(row)
    return rows


def _citation_node(paper: dict, depth: int) -> dict:
    return {
        "id": paper["paper_id"],
        "title": paper["title"],
        "publication_year": paper["publication_year"],
        "doi": paper["doi"],
        "openalex_id": paper["openalex_id"],
        "cited_by_count": paper["cited_by_count"],
        "is_core": paper["is_core"],
        "is_stub": paper["is_stub"],
        "depth": depth,
    }


def _empty_citations(key, found, direction, scope, depth, notices):
    return {
        "paper_id": key, "found": found, "direction": direction, "scope": scope,
        "depth": depth, "nodes": [], "edges": [], "truncated": False, "notices": notices,
    }


def _neighbors(key: str, direction: str) -> list[tuple[str, str, str]]:
    rows = []
    for src, dst in _CITES:
        if direction in ("references", "both") and src == key:
            rows.append((src, dst, dst))
        if direction in ("cited_by", "both") and dst == key:
            rows.append((src, dst, src))
    return rows


def explore_citations(paper_id: str, depth: int = 1, direction: str = "both",
                      scope: str = "core", max_nodes: int = MAX_NODES) -> dict:
    """Sample citation neighbourhood. Same argument rules as ``graph.citations``."""
    if direction not in DIRECTIONS:
        raise ValueError(f"direction must be one of {DIRECTIONS}")
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {SCOPES}")
    notices: list[str] = []
    depth = int(depth)
    if depth > MAX_DEPTH:
        notices.append(f"Depth {depth} requested; capped at the maximum of {MAX_DEPTH}.")
        depth = MAX_DEPTH
    depth = max(1, depth)
    max_nodes = max(1, min(int(max_nodes), MAX_NODES))

    key = parse_openalex_id(paper_id, "W")
    if not key:
        return _empty_citations(
            None, False, direction, scope, depth,
            [f"'{paper_id}' is not a valid OpenAlex work ID (expected W + digits)."])
    paper = _PAPERS.get(key)
    if paper is None:
        return _empty_citations(
            key, False, direction, scope, depth,
            [f"Paper {key} is not in the loaded graph."])
    if paper["is_stub"]:
        notices.append(f"{key} is a stub (outside the loaded corpus); only papers citing it "
                       "are loaded, not its own references.")

    nodes = {key: _citation_node(paper, 0)}
    edges: dict[tuple, dict] = {}
    hidden, stubs = set(), set()
    truncated = False
    frontier = [key]

    for level in range(1, depth + 1):
        if not frontier:
            break
        next_frontier = []
        rows = []
        for handle in frontier:
            rows.extend(_neighbors(handle, direction))
        for src, dst, neighbor in sorted(rows):
            doc = _PAPERS.get(neighbor)
            if doc is None:
                continue
            if neighbor not in nodes:
                if scope == "core" and not doc["is_core"]:
                    hidden.add(neighbor)
                    continue
                if len(nodes) >= max_nodes:
                    truncated = True
                    continue
                nodes[neighbor] = _citation_node(doc, level)
                if doc["is_stub"]:
                    stubs.add(neighbor)
                elif level < depth:
                    next_frontier.append(neighbor)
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


def find_collaborators(author_id: str, limit: int = 20) -> dict:
    """Co-authors on the sample corpus, ranked by distinct shared core papers."""
    key = parse_openalex_id(author_id, "A")
    if not key:
        return {"author": None, "core_paper_count": 0, "collaborators": [],
                "notices": [f"'{author_id}' is not a valid OpenAlex author ID (expected A + digits)."]}
    limit = max(1, min(int(limit), MAX_COLLABORATORS))
    author = get_author_details(key)
    if author is None:
        return {"author": None, "core_paper_count": 0, "collaborators": [],
                "notices": [f"Author {key} is not in the loaded corpus."]}

    mine = set(_AUTHOR_PAPERS.get(key, ()))
    shared: dict[str, set[str]] = {}
    for other, papers in _AUTHOR_PAPERS.items():
        if other == key:
            continue
        overlap = mine & set(papers)
        if overlap:
            shared[other] = overlap
    ranked = sorted(shared.items(), key=lambda item: (-len(item[1]), item[0]))[:limit]
    rows = []
    for other, papers in ranked:
        profile = _AUTHORS[other]
        rows.append({
            "author_id": other,
            "display_name": profile["display_name"],
            "openalex_id": profile["openalex_id"],
            "shared_paper_count": len(papers),
            "example_paper_ids": sorted(papers)[:5],
        })
    notices = []
    if not mine:
        notices.append(f"{key} has no active core papers in the loaded corpus.")
    elif not rows:
        notices.append(f"{key} has no co-authors on active core papers in the loaded corpus.")
    elif len(rows) == limit:
        notices.append(f"Showing the top {limit} collaborators; more may exist.")
    return {"author": author, "core_paper_count": len(mine), "collaborators": rows,
            "notices": notices}


def _years(year_from, year_to):
    yf = int(year_from) if year_from is not None else None
    yt = int(year_to) if year_to is not None else None
    if yf is not None and yt is not None and yf > yt:
        yf, yt = yt, yf
    return yf, yt


def _affiliation_groups(year_from, year_to, institution_id: str | None = None):
    groups: dict[str, tuple[set, set]] = {}
    for author, inst, paper, year in _AFFILIATIONS:
        if institution_id is not None and inst != institution_id:
            continue
        if year_from is not None and year < year_from:
            continue
        if year_to is not None and year > year_to:
            continue
        papers, authors = groups.setdefault(inst, (set(), set()))
        papers.add(paper)
        authors.add(author)
    return groups


def get_top_institutions(limit: int = 20, year_from: int | None = None,
                         year_to: int | None = None) -> list:
    yf, yt = _years(year_from, year_to)
    limit = max(1, min(int(limit), 100))
    groups = _affiliation_groups(yf, yt)
    rows = []
    for inst, (papers, authors) in groups.items():
        profile = dict(_INSTITUTIONS[inst])
        profile["paper_count"] = len(papers)
        profile["author_count"] = len(authors)
        rows.append(profile)
    rows.sort(key=lambda row: (-row["paper_count"], row["institution_id"]))
    return rows[:limit]


def get_institution_paper_count(institution_id: str, year_from: int | None = None,
                                year_to: int | None = None):
    key = parse_openalex_id(institution_id, "I")
    if not key:
        return None
    yf, yt = _years(year_from, year_to)
    groups = _affiliation_groups(yf, yt, institution_id=key)
    papers, authors = groups.get(key, (set(), set()))
    return {"institution_id": key, "paper_count": len(papers), "author_count": len(authors)}
