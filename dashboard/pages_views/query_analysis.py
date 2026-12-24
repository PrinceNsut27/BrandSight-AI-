"""Page 5: Search Query Analysis."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st
from pydantic import ValidationError as PydanticValidationError

from app.db.session import session_scope
from app.models.enums import INTENT_CATEGORIES
from app.schemas import AnalyticsFilter, SearchQueryCreate
from app.services import audit_service, query_service
from app.services.exceptions import BrandSightError


def render(audit_id: int, flt: AnalyticsFilter, _is_demo_audit: bool) -> None:
    st.header("Search Query Analysis")

    search_term = st.text_input("Search queries", placeholder="Filter by keyword, category, or persona...")
    demo_filter = st.selectbox(
        "Query Source Filter",
        options=["All Queries", "User Queries Only", "Demo Queries Only"],
    )
    is_demo_val = None if demo_filter == "All Queries" else (demo_filter == "Demo Queries Only")

    with session_scope() as session:
        queries = query_service.list_queries(
            session,
            audit_id,
            intent_category=flt.intent_category,
            search=search_term or None,
            is_demo=is_demo_val,
        )
        export_csv = query_service.export_queries_csv(session, audit_id)
        brands = audit_service.list_brands(session, audit_id)

    col_a, col_b = st.columns(2)
    col_a.download_button(
        "Export Queries CSV",
        data=export_csv,
        file_name=f"audit_{audit_id}_queries.csv",
        mime="text/csv",
        use_container_width=True,
    )
    if col_b.button("Seed 36 Labelled Demo Queries", use_container_width=True):
        with session_scope() as session:
            b_name = brands[0].name if brands else "Acme Analytics"
            b_id = brands[0].id if brands else None
            res = query_service.seed_demo_queries(
                session, audit_id, brand_name=b_name, brand_id=b_id
            )
        st.success(f"Added {res.created_count} demo queries ({res.skipped_existing} already existed).")
        st.rerun()

    if queries:
        df_q = pd.DataFrame(
            [
                {
                    "ID": q.id,
                    "Query": q.query_text,
                    "Intent": q.intent_category,
                    "Category": q.category or "",
                    "Persona": q.persona or "",
                    "Priority": q.priority,
                    "Demo": "Yes [DEMO]" if q.is_demo else "No",
                }
                for q in queries
            ]
        )
        intent_counts = df_q["Intent"].value_counts().reset_index()
        intent_counts.columns = ["Intent", "Count"]
        fig = px.bar(intent_counts, x="Intent", y="Count", title="Query Distribution by Intent")
        st.plotly_chart(fig, use_container_width=True)
        st.dataframe(df_q, use_container_width=True, hide_index=True)
    else:
        st.info("No search queries match the current filters.")

    st.divider()
    tab_add, tab_csv = st.tabs(["Add Single Query", "Import Queries CSV"])

    with tab_add:
        with st.form("add_query_form", clear_on_submit=True):
            q_text = st.text_input("Query Text *")
            q_intent = st.selectbox("Intent Category *", options=list(INTENT_CATEGORIES))
            q_cat = st.text_input("Category (optional)")
            q_persona = st.text_input("Persona (optional)")
            q_priority = st.slider("Priority (1 = highest)", min_value=1, max_value=5, value=1)
            submitted = st.form_submit_button("Add Query", type="primary")
            if submitted:
                try:
                    payload = SearchQueryCreate(
                        query_text=q_text,
                        intent_category=q_intent,  # type: ignore[arg-type]
                        brand_id=brands[0].id if brands else None,
                        category=q_cat or None,
                        persona=q_persona or None,
                        priority=q_priority,
                    )
                    with session_scope() as session:
                        query_service.create_query(session, audit_id, payload)
                    st.success("Query added.")
                    st.rerun()
                except (PydanticValidationError, BrandSightError) as exc:
                    st.error(str(exc))

    with tab_csv:
        uploaded = st.file_uploader("Upload Queries CSV", type=["csv"], key="queries_csv_upload")
        if uploaded is not None and st.button("Import Uploaded Queries CSV", type="primary"):
            try:
                content = uploaded.getvalue().decode("utf-8")
                with session_scope() as session:
                    res = query_service.import_queries_csv(
                        session,
                        audit_id,
                        content,
                        brand_id=brands[0].id if brands else None,
                    )
                st.success(
                    f"Imported {res.imported_count} of {res.total_rows} row(s) "
                    f"({res.skipped_duplicates} duplicates skipped, {res.error_count} errors)."
                )
                if res.errors:
                    st.dataframe(
                        pd.DataFrame([e.model_dump() for e in res.errors]),
                        use_container_width=True,
                        hide_index=True,
                    )
            except (UnicodeDecodeError, BrandSightError) as exc:
                st.error(str(exc))
