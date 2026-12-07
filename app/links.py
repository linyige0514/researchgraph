"""Evidence links taken only from tool payloads. Nothing is invented here."""
from __future__ import annotations

import re

from etl.common import parse_openalex_id

URL_RE = re.compile(r"https?://[^\s)>\]]+")


def collect_urls(obj, found: set[str] | None = None) -> set[str]:
    if found is None:
        found = set()
    if isinstance(obj, str):
        for match in URL_RE.findall(obj):
            found.add(match.rstrip(".,;"))
    elif isinstance(obj, dict):
        for value in obj.values():
            collect_urls(value, found)
        for pid in obj.get("example_paper_ids") or []:
            key = parse_openalex_id(str(pid), "W")
            if key:
                found.add(f"https://openalex.org/{key}")
    elif isinstance(obj, list):
        for value in obj:
            collect_urls(value, found)
    return found


def strip_ungrounded_urls(text: str, evidence: list) -> str:
    """Drop URLs the model wrote that no tool result contained."""
    allowed: set[str] = set()
    for row in evidence:
        collect_urls(row, allowed)

    def replace(match: re.Match) -> str:
        url = match.group(0).rstrip(".,;")
        if url in allowed:
            return match.group(0)
        return "[link removed: not in tool results]"

    return URL_RE.sub(replace, text or "")


def _iter_papers(data):
    if isinstance(data, list):
        for item in data:
            yield from _iter_papers(item)
        return
    if not isinstance(data, dict):
        return
    if isinstance(data.get("nodes"), list):
        yield from _iter_papers(data["nodes"])
    for person in data.get("collaborators") or []:
        if not isinstance(person, dict):
            continue
        for pid in person.get("example_paper_ids") or []:
            key = parse_openalex_id(str(pid), "W")
            if key:
                yield {"paper_id": key, "openalex_id": f"https://openalex.org/{key}"}
    if "paper_id" in data or ("id" in data and "depth" in data):
        yield data


def _paper_line(paper: dict) -> str | None:
    pid = paper.get("paper_id") or paper.get("id")
    if not pid:
        return None
    title = paper.get("title") or ""
    links = []
    if paper.get("doi"):
        links.append(f"[DOI]({paper['doi']})")
    openalex = paper.get("openalex_id")
    if not openalex:
        key = parse_openalex_id(str(pid), "W")
        if key:
            openalex = f"https://openalex.org/{key}"
    if openalex:
        links.append(f"[OpenAlex]({openalex})")
    suffix = f" — {' · '.join(links)}" if links else ""
    return f"- **{pid}** {title}{suffix}".rstrip()


def _is_trend_row(row) -> bool:
    return isinstance(row, dict) and "year" in row and "count" in row and "paper_id" not in row


def sources_markdown(evidence: list) -> str:
    """Deterministic record list. This is the grounded part of an assistant reply."""
    lines = []
    if any(row.get("notice") == "MOCK DATA" for row in evidence):
        lines.append("**MOCK DATA** — sample corpus, not the live database.")
    seen: dict[str, dict] = {}
    for row in evidence:
        if not row.get("ok"):
            if row.get("error"):
                lines.append(f"- Tool `{row.get('tool')}` failed: {row['error']}")
            continue
        data = row.get("data")
        if isinstance(data, list) and data and all(_is_trend_row(item) for item in data):
            counts = ", ".join(f"{item['year']}: {item['count']}" for item in data)
            lines.append(f"- Publication counts by year: {counts}")
            continue
        if isinstance(data, dict) and "collaborators" in data:
            author = data.get("author") or {}
            name = author.get("display_name") or author.get("author_id") or "unknown author"
            lines.append(
                f"- {name}: {data.get('core_paper_count', 0)} active core papers, "
                f"{len(data.get('collaborators') or [])} co-authors returned"
            )
            if author.get("openalex_id"):
                lines.append(f"  - [OpenAlex]({author['openalex_id']})")
        for paper in _iter_papers(data):
            pid = str(paper.get("paper_id") or paper.get("id"))
            current = seen.get(pid)
            if current is None or (not current.get("title") and paper.get("title")):
                seen[pid] = paper
    for paper in seen.values():
        line = _paper_line(paper)
        if line:
            lines.append(line)
    if len(lines) == 1 and lines[0].startswith("**MOCK DATA**"):
        lines.append("- No paper rows in the tool results.")
    return "\n".join(lines)
