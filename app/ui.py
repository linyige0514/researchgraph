"""Shared Streamlit widgets for Member 4 pages."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from app.data_source import MOCK_NOTICE, Result, banner_text


def inject_css() -> None:
    st.markdown(
        """
        <style>
        .mock-banner {
            background: #FDEBD0;
            border: 2px solid #B9770E;
            color: #6E2C00;
            font-weight: 700;
            letter-spacing: 0.06em;
            padding: 0.55rem 0.8rem;
            border-radius: 6px;
            margin: 0 0 0.75rem 0;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_global_banner(source: str) -> None:
    if source == "mock":
        st.markdown(f'<div class="mock-banner">{banner_text()}</div>', unsafe_allow_html=True)


def show_result(result: Result) -> None:
    """Show the MOCK DATA mark and the raw payload the page is rendering."""
    if result.is_mock:
        st.markdown(f'<div class="mock-banner">{MOCK_NOTICE}</div>', unsafe_allow_html=True)
        if result.error:
            st.caption(result.error)
    payload = {"source": result.source, "data": result.data}
    if result.is_mock:
        payload["notice"] = MOCK_NOTICE
    if result.error:
        payload["mock_reason"] = result.error
    with st.expander("Result payload"):
        st.json(payload)


def show_notices(notices) -> None:
    for note in notices or []:
        st.caption(note)


def show_svg(svg: str, alt: str) -> None:
    """Draw an SVG through ``st.image``. ``st.html`` sanitizes ``<svg>`` away."""
    if not svg:
        return
    st.image(svg, width="stretch", alt=alt)


def papers_table(rows: list | None) -> None:
    if not rows:
        st.info("No papers matched.")
        return
    frame = pd.DataFrame(rows)
    config = {}
    if "doi" in frame.columns:
        config["doi"] = st.column_config.LinkColumn("DOI", display_text="DOI")
    if "openalex_id" in frame.columns:
        config["openalex_id"] = st.column_config.LinkColumn("OpenAlex", display_text="OpenAlex")
    st.dataframe(frame, hide_index=True, column_config=config)


def record_fields(record: dict, fields: list[tuple[str, str]]) -> None:
    for label, key in fields:
        value = record.get(key)
        if key in {"doi", "openalex_id", "orcid"} and value:
            st.markdown(f"**{label}:** [{value}]({value})")
        else:
            st.markdown(f"**{label}:** {value if value not in (None, '') else '—'}")
