"""BrandSight AI — Streamlit Multi-Page Analytics Dashboard entry point.

Run with:
    streamlit run dashboard/app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure project root is on sys.path when invoked via `streamlit run dashboard/app.py`
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

from dashboard.components.layout import apply_page_style, render_sidebar_controls
from dashboard.pages_views import (
    audit_history,
    brand_visibility,
    citation_intelligence,
    competitor_intelligence,
    executive_overview,
    platform_comparison,
    query_analysis,
    recommendations,
)

st.set_page_config(
    page_title="BrandSight AI — Brand Visibility Platform",
    page_icon="🔍",
    layout="wide",
)

PAGES = {
    "1. Executive Overview": executive_overview.render,
    "2. Brand Visibility Analytics": brand_visibility.render,
    "3. AI Platform Comparison": platform_comparison.render,
    "4. Competitor Intelligence": competitor_intelligence.render,
    "5. Search Query Analysis": query_analysis.render,
    "6. Citation Intelligence": citation_intelligence.render,
    "7. GEO/AEO Recommendations": recommendations.render,
    "8. Audit History and Data Quality": audit_history.render,
}


def main() -> None:
    apply_page_style()
    selected_page = st.sidebar.radio("Navigation", list(PAGES.keys()), key="nav_page")
    audit_id, flt, is_demo_audit = render_sidebar_controls()

    if audit_id is None and selected_page != "8. Audit History and Data Quality":
        st.title("Welcome to BrandSight AI")
        st.info(
            "Select an audit in the sidebar, click **Load Synthetic Demo Audit**, or switch to "
            "**8. Audit History and Data Quality** to create your first audit."
        )
        return

    PAGES[selected_page](audit_id, flt, is_demo_audit)  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
