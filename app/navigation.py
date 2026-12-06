"""Page changes that must not write a widget key after that widget exists.

Streamlit raises if ``session_state["nav"]`` (or a text-input key) is assigned
after the widget with that key has already been created in the same run.
Buttons only set pending keys. ``apply_pending_navigation`` copies them onto
the widget keys at the start of the next run, before any widget is built.
"""
from __future__ import annotations

import streamlit as st

PENDING_NAV = "_pending_nav"
PENDING_PAPER_ID = "_pending_paper_id"
PENDING_AUTHOR_ID = "_pending_coauthor_id"


def queue_paper_details(paper_id: str) -> None:
    """on_click: open Paper details for this short OpenAlex id on the next run."""
    st.session_state[PENDING_NAV] = "Paper details"
    st.session_state[PENDING_PAPER_ID] = paper_id


def queue_coauthor_network(author_id: str) -> None:
    """on_click: open the coauthor network for this short OpenAlex id."""
    st.session_state[PENDING_NAV] = "Coauthor network"
    st.session_state[PENDING_AUTHOR_ID] = author_id


def apply_pending_navigation() -> None:
    """Apply queued navigation before the sidebar radio and id inputs exist."""
    page = st.session_state.pop(PENDING_NAV, None)
    if page:
        st.session_state["nav"] = page
    paper_id = st.session_state.pop(PENDING_PAPER_ID, None)
    if paper_id:
        st.session_state["paper_id"] = paper_id
        st.session_state.pop("paper_result", None)
        st.session_state.pop("paper_result_id", None)
    author_id = st.session_state.pop(PENDING_AUTHOR_ID, None)
    if author_id:
        st.session_state["coauthor_id"] = author_id
        st.session_state.pop("coauthor_result", None)
