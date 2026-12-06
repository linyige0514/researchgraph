"""Small SVG drawings for citation and co-author graphs. No extra dependencies."""
from __future__ import annotations

import math


def _xml(value) -> str:
    text = "" if value is None else str(value)
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _short(text, limit: int = 42) -> str:
    text = "" if text is None else str(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _svg_doc(width: int, height: int, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {width} {height}" '
        f'role="img" style="background:#F4F7F8;border:1px solid #D5DDE3;border-radius:8px">'
        f'<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">'
        f'<path d="M0,0 L7,3 L0,6 Z" fill="#5D6D7E"/></marker></defs>'
        f'{body}</svg>'
    )


def citation_svg(nodes: list[dict], edges: list[dict]) -> str:
    """Left-to-right layout by citation depth. Citing papers point at cited papers."""
    if not nodes:
        return ""
    width, row_h = 980, 78
    by_depth: dict[int, list[dict]] = {}
    for node in nodes:
        by_depth.setdefault(int(node.get("depth") or 0), []).append(node)
    depths = sorted(by_depth)
    height = max(220, max(len(group) for group in by_depth.values()) * row_h + 70)
    coords = {}
    for index, depth in enumerate(depths):
        group = by_depth[depth]
        x = 120 if len(depths) == 1 else 90 + (width - 180) * index / (len(depths) - 1)
        for row, node in enumerate(group):
            y = 50 + (height - 80) * (row + 1) / (len(group) + 1)
            coords[node["id"]] = (x, y)
    parts = []
    for edge in edges:
        if edge["source"] not in coords or edge["target"] not in coords:
            continue
        x1, y1 = coords[edge["source"]]
        x2, y2 = coords[edge["target"]]
        parts.append(
            f'<line x1="{x1 + 16}" y1="{y1}" x2="{x2 - 18}" y2="{y2}" '
            f'stroke="#5D6D7E" stroke-width="1.4" marker-end="url(#arrow)"/>'
        )
    for node in nodes:
        x, y = coords[node["id"]]
        if node.get("depth") == 0:
            fill = "#B9770E"
        elif node.get("is_stub") or not node.get("is_core", True):
            fill = "#7F8C8D"
        else:
            fill = "#1B4F72"
        label = _short(node.get("title") or node["id"])
        parts.append(
            f'<g><circle cx="{x}" cy="{y}" r="16" fill="{fill}"/>'
            f'<text x="{x}" y="{y + 4}" text-anchor="middle" fill="#ffffff" font-size="9">'
            f'{_xml(node["id"])}</text>'
            f'<text x="{x}" y="{y + 32}" text-anchor="middle" fill="#1C2833" font-size="11">'
            f'{_xml(label)}</text></g>'
        )
    return _svg_doc(width, height, "".join(parts))


def coauthor_svg(author: dict | None, collaborators: list[dict]) -> str:
    """Ego network: the queried author in the center, co-authors around it."""
    if not author:
        return ""
    width, height = 980, 460
    cx, cy = width / 2, height / 2
    parts = []
    radius = 168
    count = max(len(collaborators), 1)
    positions = {}
    for index, person in enumerate(collaborators):
        angle = -math.pi / 2 + 2 * math.pi * index / count
        positions[person["author_id"]] = (cx + radius * math.cos(angle), cy + radius * math.sin(angle))
    for person in collaborators:
        x, y = positions[person["author_id"]]
        width_px = 1 + min(int(person.get("shared_paper_count") or 1), 8)
        parts.append(
            f'<line x1="{cx}" y1="{cy}" x2="{x}" y2="{y}" stroke="#1B4F72" '
            f'stroke-width="{width_px}" opacity="0.75"/>'
        )
        parts.append(
            f'<text x="{(cx + x) / 2}" y="{(cy + y) / 2 - 6}" text-anchor="middle" '
            f'fill="#1C2833" font-size="11">{int(person.get("shared_paper_count") or 0)} shared</text>'
        )
    parts.append(
        f'<circle cx="{cx}" cy="{cy}" r="36" fill="#B9770E"/>'
        f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" fill="#ffffff" font-size="13">'
        f'{_xml(author.get("author_id"))}</text>'
        f'<text x="{cx}" y="{cy + 14}" text-anchor="middle" fill="#ffffff" font-size="10">'
        f'{_xml(_short(author.get("display_name"), 16))}</text>'
    )
    for person in collaborators:
        x, y = positions[person["author_id"]]
        parts.append(
            f'<g><circle cx="{x}" cy="{y}" r="26" fill="#1B4F72"/>'
            f'<text x="{x}" y="{y - 2}" text-anchor="middle" fill="#ffffff" font-size="11">'
            f'{_xml(person["author_id"])}</text>'
            f'<text x="{x}" y="{y + 12}" text-anchor="middle" fill="#ffffff" font-size="9">'
            f'{_xml(_short(person.get("display_name"), 14))}</text></g>'
        )
    return _svg_doc(width, height, "".join(parts))
