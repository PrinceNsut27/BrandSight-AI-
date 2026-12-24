"""Page 2: Brand Visibility Analytics."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from app.db.session import session_scope
from app.schemas import AnalyticsFilter
from app.services import competitor_service, metrics_service
from dashboard.components.layout import render_provenance_and_caveats


def render(audit_id: int, flt: AnalyticsFilter, is_demo_audit: bool) -> None:
    st.header("Brand Visibility Analytics")

    with session_scope() as session:
        summary = metrics_service.calculate_visibility_metrics(session, audit_id, flt)
        comp_report = competitor_service.analyze_competitors(session, audit_id, flt)

    render_provenance_and_caveats(
        sample_size=summary.sample_size,
        provenance_scope=summary.provenance_scope,
        is_demo_audit=is_demo_audit,
        caveats=summary.caveats,
    )

    if summary.sample_size == 0:
        st.info("No collected responses match the active filters.")
        return

    target_name = comp_report.target_brand_name
    if target_name and comp_report.intent_comparison:
        st.subheader(f"{target_name} Visibility by Customer Intent")
        intent_rows = [
            {
                "Intent Category": row.slice_label.replace("_", " ").title(),
                "Sample Size (n)": row.sample_size,
                "Mention Rate (%)": row.entity_mention_rates.get(target_name, 0.0),
                "Recommendation Rate (%)": row.entity_recommendation_rates.get(target_name, 0.0),
            }
            for row in comp_report.intent_comparison
        ]
        df_intent = pd.DataFrame(intent_rows)
        fig = px.bar(
            df_intent.melt(
                id_vars=["Intent Category", "Sample Size (n)"],
                value_vars=["Mention Rate (%)", "Recommendation Rate (%)"],
                var_name="Metric",
                value_name="Rate (%)",
            ),
            x="Intent Category",
            y="Rate (%)",
            color="Metric",
            barmode="group",
            hover_data=["Sample Size (n)"],
            title="Target Brand Mention & Recommendation Rate by Intent",
        )
        st.plotly_chart(fig, use_container_width=True)
        st.dataframe(df_intent, use_container_width=True, hide_index=True)

    st.subheader("Transparent Metric Audit Table")
    all_metrics = []
    for item in [
        summary.brand_mention_rate,
        summary.brand_recommendation_rate,
        summary.query_coverage,
        summary.citation_frequency,
        *summary.competitor_mention_rates,
        *summary.share_of_ai_voice,
    ]:
        if item is not None:
            all_metrics.append(
                {
                    "Metric": item.metric_name,
                    "Entity": item.entity_name or "Audit Total",
                    "Value": item.value,
                    "Numerator": item.numerator,
                    "Denominator": item.denominator,
                    "Counting Unit": item.counting_unit,
                    "Sample Size": item.sample_size,
                    "Provenance": item.provenance_scope,
                }
            )
    st.dataframe(pd.DataFrame(all_metrics), use_container_width=True, hide_index=True)
