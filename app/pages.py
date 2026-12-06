"""Streamlit pages. Each page calls ``app.data_source`` and does not run AQL."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from app import data_source
from app.ui import papers_table, record_fields, show_notices, show_result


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
        "- **Publication trends** — active core papers per year"
    )


def page_search() -> None:
    st.header("Paper search")
    st.caption("Keyword: `queries.papers.search_papers`. Semantic: `queries.semantic.semantic_search`.")
    mode = st.radio("Mode", ["Keyword", "Semantic"], horizontal=True, key="search_mode")
    if mode == "Semantic":
        st.caption(
            "Live semantic search calls OpenAI (`text-embedding-3-small`) and then the database. "
            "It needs `OPENAI_API_KEY`. Sample mode ranks the fixture text by token overlap and is marked MOCK DATA."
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
    if st.button("Open paper details"):
        st.session_state["paper_id"] = choice.split(" — ", 1)[0]
        st.session_state["nav"] = "Paper details"
        st.rerun()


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


PAGES = {
    "Home": page_home,
    "Paper search": page_search,
    "Paper details": page_paper,
    "Publication trends": page_trends,
}
