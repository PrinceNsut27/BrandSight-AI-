"""Page 4: Competitor Intelligence."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from app.db.session import session_scope
from app.schemas import AnalyticsFilter
from app.services import competitor_service, reporting_service
from dashboard.components.layout import render_provenance_and_caveats


def render(audit_id: int, flt: AnalyticsFilter, is_demo_audit: bool) -> None:
    st.header("Competitor Intelligence")

    with session_scope() as session:
        report = competitor_service.analyze_competitors(session, audit_id, flt)
        matrix_csv = reporting_service.export_competitor_matrix_csv(session, audit_id, flt)
        gaps_csv = reporting_service.export_visibility_gaps_csv(session, audit_id, flt)

    render_provenance_and_caveats(
        sample_size=report.sample_size,
        provenance_scope=report.provenance_scope,
        is_demo_audit=is_demo_audit,
        caveats=report.comparability_warnings,
    )

    if report.sample_size == 0:
        st.info("No responses available for competitor benchmarking in the selected slice.")
        return

    st.subheader("Target Brand vs. Competitors Benchmark")
    df_bench = pd.DataFrame([b.model_dump() for b in report.benchmarks])
    if not df_bench.empty:
        fig = px.bar(
            df_bench,
            x="entity_name",
            y=["mention_rate", "recommendation_rate", "share_of_ai_voice"],
            barmode="group",
            labels={"entity_name": "Entity", "value": "Percentage (%)", "variable": "Metric"},
            title=f"Competitive Visibility Comparison (n={report.sample_size})",
        )
        st.plotly_chart(fig, use_container_width=True)
        st.dataframe(df_bench, use_container_width=True, hide_index=True)

    st.subheader(f"Visibility Gap Queries ({len(report.visibility_gaps)})")
    st.download_button(
        "Export Visibility Gaps CSV",
        data=gaps_csv,
        file_name=f"audit_{audit_id}_visibility_gaps.csv",
        mime="text/csv",
    )
    if report.visibility_gaps:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Query ID": g.query_id,
                        "Query": g.query_text,
                        "Intent": g.intent_category,
                        "Competitors Present": ", ".join(g.competitors_present),
                        "Platforms": ", ".join(g.platforms),
                        "Responses": g.response_count,
                    }
                    for g in report.visibility_gaps
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No queries found where competitors appear and the target brand is absent.")

    st.subheader("Query-Level Brand Presence Matrix")
    st.download_button(
        "Export Presence Matrix CSV",
        data=matrix_csv,
        file_name=f"audit_{audit_id}_presence_matrix.csv",
        mime="text/csv",
    )
    matrix_rows = []
    for row in report.query_presence_matrix:
        flat = {
            "Query": row.query_text,
            "Intent": row.intent_category,
            "Responses": row.response_count,
        }
        for ent, present in row.entity_presence.items():
            flat[ent] = "Present" if present else "Absent"
        matrix_rows.append(flat)
    if matrix_rows:
        st.dataframe(pd.DataFrame(matrix_rows), use_container_width=True, hide_index=True)
