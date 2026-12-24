"""Page 6: Citation Intelligence."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from app.db.session import session_scope
from app.schemas import AnalyticsFilter
from app.services import citation_service, reporting_service
from dashboard.components.layout import render_provenance_and_caveats


def render(audit_id: int, flt: AnalyticsFilter, is_demo_audit: bool) -> None:
    st.header("Citation Intelligence")

    with session_scope() as session:
        report = citation_service.analyze_citations(session, audit_id, flt)
        cit_csv = reporting_service.export_citations_csv(session, audit_id, flt)

    render_provenance_and_caveats(
        sample_size=report.sample_size,
        provenance_scope=report.provenance_scope,
        is_demo_audit=is_demo_audit,
        caveats=report.caveats,
    )

    c1, c2, c3 = st.columns(3)
    c1.metric("Total Unique Citations", report.total_citations)
    c2.metric("Responses with Citations", f"{report.responses_with_citations}/{report.sample_size}")
    c3.metric("Citations / Response", f"{report.citations_per_response:.2f}")

    st.download_button(
        "Export Citations CSV",
        data=cit_csv,
        file_name=f"audit_{audit_id}_citations.csv",
        mime="text/csv",
    )

    if not report.by_domain:
        st.info(
            "No valid URL citations were found in the collected responses for this slice. "
            "BrandSight AI never fabricates missing citations."
        )
        return

    df_dom = pd.DataFrame(
        [
            {
                "Domain": d.domain,
                "Total Citations": d.total_citations,
                "Distinct Responses": d.distinct_responses,
                "Share (%)": d.citation_share_pct,
                "Inferred Source Type": d.source_type_inferred,
                "Associated Entities": ", ".join(d.associated_entities),
            }
            for d in report.by_domain
        ]
    )
    fig = px.bar(
        df_dom.head(15),
        x="Domain",
        y="Total Citations",
        color="Inferred Source Type",
        title="Top Cited Domains (Extracted Strictly from Collected Responses)",
    )
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(df_dom, use_container_width=True, hide_index=True)

    st.subheader("URL-Level Citation Table")
    st.dataframe(
        pd.DataFrame([u.model_dump() for u in report.by_url]),
        use_container_width=True,
        hide_index=True,
    )
