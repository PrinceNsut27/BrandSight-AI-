"""Page 3: AI Platform Comparison."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from app.db.session import session_scope
from app.schemas import AnalyticsFilter
from app.services import citation_service, competitor_service
from dashboard.components.layout import render_provenance_and_caveats


def render(audit_id: int, flt: AnalyticsFilter, is_demo_audit: bool) -> None:
    st.header("AI Platform Comparison")

    with session_scope() as session:
        comp_report = competitor_service.analyze_competitors(session, audit_id, flt)
        cit_report = citation_service.analyze_citations(session, audit_id, flt)

    render_provenance_and_caveats(
        sample_size=comp_report.sample_size,
        provenance_scope=comp_report.provenance_scope,
        is_demo_audit=is_demo_audit,
        caveats=comp_report.comparability_warnings,
    )

    if not comp_report.platform_comparison:
        st.info("No platform-level data available for the current filters.")
        return

    rows = []
    for p in comp_report.platform_comparison:
        for entity_name, m_rate in p.entity_mention_rates.items():
            rows.append(
                {
                    "Platform": p.slice_label,
                    "Sample Size (n)": p.sample_size,
                    "Entity": entity_name,
                    "Mention Rate (%)": m_rate,
                    "Recommendation Rate (%)": p.entity_recommendation_rates.get(entity_name, 0.0),
                }
            )

    df_plat = pd.DataFrame(rows)
    fig = px.bar(
        df_plat,
        x="Platform",
        y="Mention Rate (%)",
        color="Entity",
        barmode="group",
        hover_data=["Sample Size (n)", "Recommendation Rate (%)"],
        title="Entity Mention Rate Across AI Platforms",
    )
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(df_plat, use_container_width=True, hide_index=True)

    st.subheader("Citation Density by Platform")
    if cit_report.by_platform:
        df_cit_p = pd.DataFrame(
            [
                {
                    "Platform": p.slice_label,
                    "Responses (n)": p.response_count,
                    "Total Citations": p.citation_count,
                    "Citations / Response": p.citations_per_response,
                    "Top Domains": ", ".join(p.top_domains),
                }
                for p in cit_report.by_platform
            ]
        )
        st.dataframe(df_cit_p, use_container_width=True, hide_index=True)
