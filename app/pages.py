"""Streamlit pages. Each page calls ``app.data_source`` and does not run AQL."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from app import data_source
from app.assistant import MISSING_KEY_MESSAGE, answer, llm_configured
from app.navigation import queue_coauthor_network, queue_paper_details
from app.network import citation_svg, coauthor_svg
from app.tools import TOOLS
from app.ui import papers_table, record_fields, show_notices, show_result, show_svg


def page_home() -> None:
    st.header("ResearchGraph")
    st.write(
        "Academic literature analytics for the AI/ML OpenAlex corpus. "
        "Search, profiles, and trends use Xiao's query functions. "
        "Citation and co-author networks use Ruoqi's graph tools. "
        "The database account is read-only."
    )
    source = data_source.preferred_source()
    try:
        trends = data_source.get_publication_trends()
    except data_source.DataSourceError as exc:
        st.error(str(exc))
        return
    paper_count = sum(row["count"] for row in trends.data)
    year_span = "—"
    if trends.data:
        year_span = f"{trends.data[0]['year']}–{trends.data[-1]['year']}"
    left, middle, right = st.columns(3)
    left.metric("Data source", "MOCK DATA" if source == "mock" else "Live ArangoDB")
    middle.metric("Active core papers", paper_count)
    right.metric("Years covered", year_span)
    show_result(trends)
    st.subheader("What you can do")
    st.markdown(
        "- **Paper search** — keyword title search, or semantic search over embeddings\n"
        "- **Paper details** — one work by its OpenAlex short key, with DOI and OpenAlex links\n"
        "- **Publication trends** — active core papers per year\n"
        "- **Authors and institutions** — profiles plus institution paper counts\n"
        "- **Citation network** and **Coauthor network** — graph traversals with the edges drawn\n"
        "- **Research assistant** — LangChain, limited to the approved read-only tools"
    )


def page_search() -> None:
    st.header("Paper search")
    st.caption("Keyword: `queries.papers.search_papers`. Semantic: `queries.semantic.semantic_search`.")
    mode = st.radio("Mode", ["Keyword", "Semantic"], horizontal=True, key="search_mode")
    if mode == "Semantic":
        mismatch = data_source.semantic_incompatibility()
        if data_source.get_mode() != "mock" and mismatch:
            st.caption(mismatch)
        else:
            st.caption(
                "Sample mode ranks the fixture text by token overlap and is marked MOCK DATA. "
                "A live OpenAI corpus uses queries.semantic.semantic_search and needs OPENAI_API_KEY."
            )
    default = "graph" if data_source.preferred_source() == "mock" else ""
    if "search_query" not in st.session_state:
        st.session_state["search_query"] = default
    query = st.text_input("Query", key="search_query")
    limit = st.slider("Maximum papers", min_value=1, max_value=20, value=10)
    submitted = st.button("Search", type="primary")
    auto = data_source.preferred_source() == "mock" and "search_result" not in st.session_state
    if submitted or auto:
        try:
            if mode == "Keyword":
                result = data_source.search_papers(query, limit=limit)
            else:
                result = data_source.semantic_search(query, limit=limit)
        except data_source.DataSourceError as exc:
            st.error(str(exc))
            return
        st.session_state["search_result"] = result
    result = st.session_state.get("search_result")
    if result is None:
        st.info("Enter a query and press Search.")
        return
    show_result(result)
    papers_table(result.data)
    if not result.data:
        return
    labels = [f"{row['paper_id']} — {row.get('title') or '(untitled)'}" for row in result.data]
    choice = st.selectbox("Open a paper", labels, key="search_choice")
    st.button(
        "Open paper details",
        on_click=queue_paper_details,
        args=(choice.split(" — ", 1)[0],),
    )


def page_paper() -> None:
    st.header("Paper details")
    st.caption("`queries.papers.get_paper_details` — pass a short key such as W100.")
    if "paper_id" not in st.session_state:
        st.session_state["paper_id"] = "W100" if data_source.preferred_source() == "mock" else ""
    st.text_input("OpenAlex paper id", key="paper_id")
    submitted = st.button("Load paper", type="primary")
    auto = data_source.preferred_source() == "mock" and "paper_result" not in st.session_state
    paper_id = st.session_state.get("paper_id", "")
    if (submitted or auto) and paper_id.strip():
        try:
            st.session_state["paper_result"] = data_source.get_paper_details(paper_id.strip())
            st.session_state["paper_result_id"] = paper_id.strip()
        except data_source.DataSourceError as exc:
            st.error(str(exc))
            return
    result = st.session_state.get("paper_result")
    if result is None:
        st.info("Enter a paper id and press Load paper.")
        return
    if st.session_state.get("paper_result_id") != paper_id.strip() and not submitted and not auto:
        st.caption("Press Load paper to refresh this id.")
    show_result(result)
    paper = result.data
    if not paper:
        st.warning(f"No paper with id {paper_id.strip() or '(empty)'} is loaded.")
        return
    st.subheader(paper.get("title") or paper["paper_id"])
    record_fields(paper, [
        ("Paper id", "paper_id"),
        ("Year", "publication_year"),
        ("DOI", "doi"),
        ("OpenAlex", "openalex_id"),
    ])
    st.markdown("**Abstract**")
    st.write(paper.get("abstract_text") or "No abstract is stored for this paper.")


def page_trends() -> None:
    st.header("Publication trends")
    st.caption("`queries.papers.get_publication_trends` — active core papers by publication year.")
    try:
        result = data_source.get_publication_trends()
    except data_source.DataSourceError as exc:
        st.error(str(exc))
        return
    show_result(result)
    rows = result.data or []
    if not rows:
        st.info("No publication years are loaded.")
        return
    frame = pd.DataFrame(rows)
    st.bar_chart(frame, x="year", y="count", x_label="Publication year", y_label="Active core papers",
                 sort=False)
    st.dataframe(frame, hide_index=True)


def _node_rows(nodes: list[dict]) -> list[dict]:
    """Keep the columns that fit on a page; the payload expander still has the rest."""
    keep = ("id", "title", "publication_year", "depth", "doi", "openalex_id", "is_stub")
    return [{key: node.get(key) for key in keep} for node in nodes]


def _optional_year(text: str):
    text = (text or "").strip()
    if not text:
        return None
    return int(text)


def page_entities() -> None:
    st.header("Authors and institutions")
    st.caption(
        "Profiles: `queries.entities`. Counts and co-authors: "
        "`graph.institutions` and `graph.collaborators`."
    )
    author_tab, institution_tab = st.tabs(["Author", "Institution"])
    with author_tab:
        _author_panel()
    with institution_tab:
        _institution_panel()


def _author_panel() -> None:
    if "author_id" not in st.session_state:
        st.session_state["author_id"] = "A1" if data_source.preferred_source() == "mock" else ""
    st.text_input("OpenAlex author id", key="author_id")
    submitted = st.button("Load author", type="primary")
    auto = data_source.preferred_source() == "mock" and "author_bundle" not in st.session_state
    author_id = st.session_state.get("author_id", "").strip()
    if (submitted or auto) and author_id:
        try:
            profile = data_source.get_author_details(author_id)
            collabs = data_source.find_collaborators(author_id)
        except data_source.DataSourceError as exc:
            st.error(str(exc))
            return
        st.session_state["author_bundle"] = (profile, collabs)
    bundle = st.session_state.get("author_bundle")
    if not bundle:
        st.info("Enter an author id such as A1.")
        return
    profile, collabs = bundle
    show_result(profile)
    if not profile.data:
        st.warning("That author is not loaded.")
        return
    record_fields(profile.data, [
        ("Author id", "author_id"),
        ("Name", "display_name"),
        ("OpenAlex", "openalex_id"),
        ("ORCID", "orcid"),
    ])
    show_result(collabs)
    show_notices(collabs.data.get("notices"))
    st.markdown(f"**Active core papers:** {collabs.data.get('core_paper_count', 0)}")
    rows = collabs.data.get("collaborators") or []
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True)
    else:
        st.info("No co-authors on active core papers.")
    st.button(
        "Open coauthor network",
        on_click=queue_coauthor_network,
        args=(profile.data["author_id"],),
    )


def _institution_panel() -> None:
    if "institution_id" not in st.session_state:
        st.session_state["institution_id"] = "I10" if data_source.preferred_source() == "mock" else ""
    st.text_input("OpenAlex institution id", key="institution_id")
    left, right = st.columns(2)
    year_from_text = left.text_input("Year from", key="inst_year_from", placeholder="2021")
    year_to_text = right.text_input("Year to", key="inst_year_to", placeholder="2025")
    submitted = st.button("Load institution", type="primary")
    auto = data_source.preferred_source() == "mock" and "inst_bundle" not in st.session_state
    institution_id = st.session_state.get("institution_id", "").strip()
    if (submitted or auto) and institution_id:
        try:
            year_from = _optional_year(year_from_text)
            year_to = _optional_year(year_to_text)
        except ValueError:
            st.error("Years must be integers.")
            return
        try:
            profile = data_source.get_institution_details(institution_id)
            counts = data_source.get_institution_paper_count(
                institution_id, year_from=year_from, year_to=year_to)
            top = data_source.get_top_institutions(limit=20, year_from=year_from, year_to=year_to)
        except data_source.DataSourceError as exc:
            st.error(str(exc))
            return
        st.session_state["inst_bundle"] = (profile, counts, top)
    bundle = st.session_state.get("inst_bundle")
    if not bundle:
        st.info("Enter an institution id such as I10.")
        return
    profile, counts, top = bundle
    show_result(profile)
    if profile.data:
        record_fields(profile.data, [
            ("Institution id", "institution_id"),
            ("Name", "display_name"),
            ("Country", "country_code"),
            ("Type", "institution_type"),
            ("OpenAlex", "openalex_id"),
        ])
    else:
        st.warning("That institution profile is not loaded.")
    show_result(counts)
    if counts.data:
        c1, c2 = st.columns(2)
        c1.metric("Distinct core papers", counts.data["paper_count"])
        c2.metric("Authors observed", counts.data["author_count"])
    show_result(top)
    rows = top.data or []
    if not rows:
        st.info("No institutions in this year range.")
        return
    frame = pd.DataFrame(rows)
    st.bar_chart(frame, x="institution_id", y="paper_count",
                 x_label="Institution", y_label="Distinct core papers", sort=False)
    st.dataframe(frame, hide_index=True)


def page_citations() -> None:
    st.header("Citation network")
    st.caption("`graph.citations.explore_citations`. Edges point from the citing paper to the cited paper.")
    if "cite_paper" not in st.session_state and data_source.preferred_source() == "mock":
        st.session_state["cite_paper"] = "W400"
    c1, c2, c3, c4 = st.columns(4)
    c1.text_input("Paper id", key="cite_paper")
    depth = c2.selectbox("Depth", [1, 2], index=1, key="cite_depth")
    direction = c3.selectbox("Direction", ["references", "cited_by", "both"], key="cite_direction")
    scope = c4.selectbox("Scope", ["core", "all"], key="cite_scope")
    submitted = st.button("Explore", type="primary")
    auto = data_source.preferred_source() == "mock" and "cite_result" not in st.session_state
    paper_id = (st.session_state.get("cite_paper") or "").strip()
    if (submitted or auto) and paper_id:
        try:
            result = data_source.explore_citations(
                paper_id, depth=int(depth), direction=direction, scope=scope)
        except ValueError as exc:
            st.error(str(exc))
            return
        except data_source.DataSourceError as exc:
            st.error(str(exc))
            return
        st.session_state["cite_result"] = result
    result = st.session_state.get("cite_result")
    if result is None:
        st.info("Enter a paper id such as W400.")
        return
    show_result(result)
    graph = result.data or {}
    show_notices(graph.get("notices"))
    if not graph.get("found"):
        st.warning("That paper is not in the loaded graph.")
        return
    drawing = citation_svg(graph.get("nodes") or [], graph.get("edges") or [])
    if drawing:
        show_svg(drawing, "Citation network. Arrows point from the citing paper to the cited paper.")
    st.subheader("Nodes")
    papers_table(_node_rows(graph.get("nodes") or []))
    st.subheader("Edges")
    edges = graph.get("edges") or []
    if edges:
        st.dataframe(pd.DataFrame(edges), hide_index=True)
    else:
        st.info("No citation edges in this slice of the graph.")


def page_coauthors() -> None:
    st.header("Coauthor network")
    st.caption("`graph.collaborators.find_collaborators`. Strength is the number of distinct shared core papers.")
    if "coauthor_id" not in st.session_state and data_source.preferred_source() == "mock":
        st.session_state["coauthor_id"] = "A1"
    left, right = st.columns([2, 1])
    left.text_input("Author id", key="coauthor_id")
    limit = right.slider("Collaborators", min_value=1, max_value=20, value=10, key="coauthor_limit")
    submitted = st.button("Find coauthors", type="primary")
    auto = data_source.preferred_source() == "mock" and "coauthor_result" not in st.session_state
    author_id = (st.session_state.get("coauthor_id") or "").strip()
    if (submitted or auto) and author_id:
        try:
            st.session_state["coauthor_result"] = data_source.find_collaborators(author_id, limit=limit)
        except data_source.DataSourceError as exc:
            st.error(str(exc))
            return
    result = st.session_state.get("coauthor_result")
    if result is None:
        st.info("Enter an author id such as A1.")
        return
    show_result(result)
    payload = result.data or {}
    show_notices(payload.get("notices"))
    author = payload.get("author")
    if not author:
        st.warning("That author is not in the loaded corpus.")
        return
    st.markdown(
        f"**{author.get('display_name') or author['author_id']}** · "
        f"{payload.get('core_paper_count', 0)} active core papers"
    )
    if author.get("openalex_id"):
        st.markdown(f"[OpenAlex]({author['openalex_id']})")
    drawing = coauthor_svg(author, payload.get("collaborators") or [])
    if drawing:
        show_svg(drawing, "Coauthor network. Line labels are distinct shared core papers.")
    rows = payload.get("collaborators") or []
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True)
    else:
        st.info("No co-authors on active core papers.")


def page_chat() -> None:
    st.header("Research assistant")
    st.caption("LangChain may call only the six read-only tools in `graph/tools.py`. It does not write AQL.")
    if not llm_configured():
        st.info(MISSING_KEY_MESSAGE)
        st.markdown("**Approved tools**")
        for name in TOOLS:
            st.markdown(f"- `{name}`")
        return
    if "chat" not in st.session_state:
        st.session_state["chat"] = []
    for message in st.session_state["chat"]:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message.get("evidence"):
                with st.expander("Tool results"):
                    st.json(message["evidence"])
    prompt = st.chat_input("Ask about papers, authors, or citations")
    if not prompt:
        return
    history = list(st.session_state["chat"])
    st.session_state["chat"].append({"role": "user", "content": prompt})
    result = answer(prompt, history=history)
    content = result["answer"] if result["ok"] else result["error"]
    st.session_state["chat"].append({
        "role": "assistant",
        "content": content,
        "evidence": result.get("evidence") or [],
    })
    st.rerun()


PAGES = {
    "Home": page_home,
    "Paper search": page_search,
    "Paper details": page_paper,
    "Publication trends": page_trends,
    "Authors and institutions": page_entities,
    "Citation network": page_citations,
    "Coauthor network": page_coauthors,
    "Research assistant": page_chat,
}
