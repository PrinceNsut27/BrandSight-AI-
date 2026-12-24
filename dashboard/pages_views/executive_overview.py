"""Page 1: Executive Overview."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from app.db.session import session_scope
from app.schemas import AnalyticsFilter
from app.services import competitor_service, metrics_service, reporting_service
from dashboard.components.layout import render_provenance_and_caveats


def render(audit_id: int, flt: AnalyticsFilter, is_demo_audit: bool) -> None:
    st.header("Executive Overview")

    with session_scope() as session:
        summary = metrics_service.calculate_visibility_metrics(session, audit_id, flt)
        comp_report = competitor_service.analyze_competitors(session, audit_id, flt)
        pdf_bytes = reporting_service.generate_audit_pdf_bytes(session, audit_id, flt)
        metrics_csv = reporting_service.export_metrics_csv(session, audit_id, flt)

    render_provenance_and_caveats(
        sample_size=summary.sample_size,
        provenance_scope=summary.provenance_scope,
        is_demo_audit=is_demo_audit,
        caveats=list(dict.fromkeys([*summary.caveats, *comp_report.comparability_warnings])),
    )

    # Export bar
    exp_col1, exp_col2, _ = st.columns([1.2, 1.2, 3])
    exp_col1.download_button(
        "Download PDF Audit Report",
        data=pdf_bytes,
        file_name=f"brandsight_audit_{audit_id}_report.pdf",
        mime="application/pdf",
        use_container_width=True,
    )
    exp_col2.download_button(
        "Download Metrics CSV",
        data=metrics_csv,
        file_name=f"brandsight_audit_{audit_id}_metrics.csv",
        mime="text/csv",
        use_container_width=True,
    )

    if summary.sample_size == 0:
        st.info(
            "No collected AI responses match the current filters. "
            "Add responses in **Audit History and Data Quality** and click **Run Analysis Pipeline**."
        )
        return

    c1, c2, c3, c4 = st.columns(4)
    bm = summary.brand_mention_rate
    br = summary.brand_recommendation_rate
    qc = summary.query_coverage
    cf = summary.citation_frequency

    c1.metric(
        "Brand Mention Rate",
        f"{bm.value:.1f}%" if bm and bm.is_defined else "N/A",
        help="Distinct responses mentioning target brand / total filtered responses.",
    )
    c2.metric(
        "Brand Recommendation Rate",
        f"{br.value:.1f}%" if br and br.is_defined else "N/A",
        help="Distinct responses with explicit_recommendation / total filtered responses.",
    )
    c3.metric(
        "Query Coverage",
        f"{qc.value:.1f}%" if qc and qc.is_defined else "N/A",
        help="Distinct queries where target brand appears / distinct queries with responses.",
    )
    c4.metric(
        "Citation Frequency",
        f"{cf.value:.2f}" if cf.is_defined else "N/A",
        help="Unique valid URL citations per collected response.",
    )

    chart_col1, chart_col2 = st.columns(2)

    with chart_col1:
        st.subheader("Share of AI Voice")
        sov_rows = [
            {"Entity": m.entity_name or "Unknown", "Share (%)": m.value, "Type": m.entity_type}
            for m in summary.share_of_ai_voice
            if m.value > 0
        ]
        if sov_rows:
            fig_sov = px.pie(
                pd.DataFrame(sov_rows),
                names="Entity",
                values="Share (%)",
                hole=0.45,
                title=f"Share of AI Voice (n={summary.sample_size} responses)",
            )
            st.plotly_chart(fig_sov, use_container_width=True)
        else:
            st.info("No tracked brand or competitor mentions detected in this slice.")

    with chart_col2:
        st.subheader("Mention vs. Recommendation Rate")
        if comp_report.benchmarks:
            df_bench = pd.DataFrame(
                [
                    {
                        "Entity": b.entity_name,
                        "Mention Rate (%)": b.mention_rate,
                        "Recommendation Rate (%)": b.recommendation_rate,
                    }
                    for b in comp_report.benchmarks
                ]
            )
            fig_bar = px.bar(
                df_bench.melt(id_vars="Entity", var_name="Metric", value_name="Rate (%)"),
                x="Entity",
                y="Rate (%)",
                color="Metric",
                barmode="group",
                title=f"Entity Visibility Benchmark (n={summary.sample_size})",
            )
            st.plotly_chart(fig_bar, use_container_width=True)
        else:
            st.info("Configure a target brand and competitors to view benchmarks.")

    st.subheader(f"Top Visibility Gaps ({len(comp_report.visibility_gaps)} queries)")
    if comp_report.visibility_gaps:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Query": g.query_text,
                        "Intent": g.intent_category,
                        "Competitors Present": ", ".join(g.competitors_present),
                        "Platforms": ", ".join(g.platforms),
                        "Responses (n)": g.response_count,
                    }
                    for g in comp_report.visibility_gaps[:10]
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.success("No query-level visibility gaps detected in the current slice.")
