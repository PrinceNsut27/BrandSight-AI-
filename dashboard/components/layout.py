"""Shared Streamlit layout, sidebar filters, provenance banners, and DB helpers."""

from __future__ import annotations

from datetime import datetime, time, timezone

import streamlit as st

from app.db.init_db import init_db, seed_demo_data
from app.db.session import session_scope
from app.models.enums import INTENT_CATEGORIES, PROVENANCE_VALUES
from app.schemas import AnalyticsFilter
from app.services import (
    audit_service,
    citation_service,
    detection_service,
    metrics_service,
    recommendation_service,
    response_service,
)


def apply_page_style() -> None:
    """Apply clean B2B SaaS visual styling across all dashboard pages."""
    st.markdown(
        """
        <style>
        .block-container { padding-top: 1.5rem; padding-bottom: 2.5rem; }
        div[data-testid="stMetric"] {
            background-color: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 0.85rem 1rem;
        }
        .demo-banner {
            background-color: #FFFBEB;
            border-left: 4px solid #D97706;
            color: #92400E;
            padding: 0.75rem 1rem;
            border-radius: 6px;
            margin-bottom: 1rem;
            font-size: 0.92rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def ensure_db_ready() -> None:
    """Ensure SQLite tables and baseline AI platforms exist before UI queries run."""
    if not st.session_state.get("_db_initialized"):
        init_db(seed_platforms=True)
        st.session_state["_db_initialized"] = True


def render_sidebar_controls() -> tuple[int | None, AnalyticsFilter, bool]:
    """Render sidebar audit selector, global analytics filters, and analysis actions.

    Returns ``(selected_audit_id, analytics_filter, is_demo_audit)``.
    """
    ensure_db_ready()
    st.sidebar.title("BrandSight AI")
    st.sidebar.caption("AI Search Intelligence & Brand Visibility")

    with session_scope() as session:
        audits = audit_service.list_audits(session, include_archived=True)
        platforms = response_service.list_platforms(session, active_only=True)

    if not audits:
        st.sidebar.info("No audits found yet. Create one in 'Audit History & Data Quality' or seed the synthetic demo audit below.")
        if st.sidebar.button("Load Synthetic Demo Audit", use_container_width=True):
            with st.spinner("Seeding labelled synthetic_demo audit..."):
                with session_scope() as session:
                    res = seed_demo_data(session, reset_demo=False)
                st.sidebar.success(res.message)
                st.rerun()
        return None, AnalyticsFilter(), False

    audit_labels = {
        a.id: f"{'[DEMO] ' if a.is_demo else ''}{a.name} (#{a.id}, {a.status})"
        for a in audits
    }
    audit_ids = [a.id for a in audits]
    selected_audit_id = st.sidebar.selectbox(
        "Active Audit",
        options=audit_ids,
        format_func=lambda aid: audit_labels[aid],
        key="selected_audit_id",
    )
    selected_audit = next(a for a in audits if a.id == selected_audit_id)

    st.sidebar.divider()
    st.sidebar.subheader("Analytics Filters")

    platform_options: list[int | None] = [None] + [p.id for p in platforms]
    platform_map = {p.id: p.name for p in platforms}
    selected_platform = st.sidebar.selectbox(
        "AI Platform",
        options=platform_options,
        format_func=lambda pid: "All Platforms" if pid is None else platform_map[pid],
        key="filter_platform_id",
    )

    intent_options: list[str | None] = [None, *INTENT_CATEGORIES]
    selected_intent = st.sidebar.selectbox(
        "Query Intent",
        options=intent_options,
        format_func=lambda x: "All Intents" if x is None else x.replace("_", " ").title(),
        key="filter_intent_category",
    )

    prov_options: list[str | None] = [None, *PROVENANCE_VALUES]
    selected_provenance = st.sidebar.selectbox(
        "Data Provenance",
        options=prov_options,
        format_func=lambda x: "All Provenance" if x is None else x,
        key="filter_provenance",
    )

    use_dates = st.sidebar.checkbox("Filter by Collection Date", value=False, key="filter_use_dates")
    date_from_dt: datetime | None = None
    date_to_dt: datetime | None = None
    if use_dates:
        col1, col2 = st.sidebar.columns(2)
        d_from = col1.date_input("From", key="filter_date_from")
        d_to = col2.date_input("To", key="filter_date_to")
        date_from_dt = datetime.combine(d_from, time.min, tzinfo=timezone.utc)
        date_to_dt = datetime.combine(d_to, time.max, tzinfo=timezone.utc)

    flt = AnalyticsFilter(
        platform_id=selected_platform,
        intent_category=selected_intent,  # type: ignore[arg-type]
        provenance=selected_provenance,  # type: ignore[arg-type]
        date_from=date_from_dt,
        date_to=date_to_dt,
    )

    st.sidebar.divider()
    if st.sidebar.button("Run Analysis Pipeline", type="primary", use_container_width=True):
        with st.spinner("Running detection, citation extraction, metrics, and recommendations..."):
            with session_scope() as session:
                det = detection_service.detect_mentions_for_audit(session, selected_audit_id)
                cit = citation_service.extract_citations_for_audit(session, selected_audit_id)
                metrics_service.persist_visibility_metrics(session, selected_audit_id)
                recs = recommendation_service.generate_recommendations(session, selected_audit_id)
            st.sidebar.success(
                f"Processed {det.responses_processed} response(s), "
                f"{det.mentions_created} mention(s), {cit.citations_extracted} citation(s), "
                f"{len(recs)} recommendation(s)."
            )
            st.rerun()

    if st.sidebar.button("Load Synthetic Demo Audit", use_container_width=True):
        with st.spinner("Checking synthetic demo dataset..."):
            with session_scope() as session:
                res = seed_demo_data(session, reset_demo=False)
            st.sidebar.info(res.message)
            st.rerun()

    return selected_audit_id, flt, selected_audit.is_demo


def render_provenance_and_caveats(
    *,
    sample_size: int,
    provenance_scope: str,
    is_demo_audit: bool,
    caveats: list[str],
) -> None:
    """Display transparent sample-size, provenance, and synthetic-demo notices."""
    if is_demo_audit or provenance_scope in {"synthetic_demo", "mixed"}:
        st.markdown(
            '<div class="demo-banner"><strong>Synthetic / Demo Data Notice:</strong> '
            "This view includes <code>synthetic_demo</code> records for demonstration purposes. "
            "Do not present synthetic records as live AI platform measurements.</div>",
            unsafe_allow_html=True,
        )

    st.caption(f"Sample size: **n = {sample_size} responses** | Provenance scope: **`{provenance_scope}`**")
    if caveats:
        with st.expander(f"Methodology Caveats & Warnings ({len(caveats)})", expanded=False):
            for c in caveats:
                st.warning(c)
