"""ResearchGraph Streamlit entry point.

From the repository root:

    streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import streamlit as st

from app.data_source import preferred_source
from app.navigation import apply_pending_navigation
from app.pages import PAGES
from app.ui import inject_css, render_global_banner


def main() -> None:
    st.set_page_config(page_title="ResearchGraph", layout="wide")
    apply_pending_navigation()
    inject_css()
    source = preferred_source()
    st.sidebar.title("ResearchGraph")
    st.sidebar.caption("OpenAlex · ArangoDB · read-only")
    if source == "mock":
        st.sidebar.markdown('<div class="mock-banner">MOCK DATA</div>', unsafe_allow_html=True)
    else:
        st.sidebar.caption("Data source: live ArangoDB")
    page = st.sidebar.radio("Pages", list(PAGES), key="nav")
    render_global_banner(source)
    PAGES[page]()


main()
