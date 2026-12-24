"""Page 8: Audit History, Setup, Response Ingestion & Data Quality."""

from __future__ import annotations

import pandas as pd
import streamlit as st
from pydantic import ValidationError as PydanticValidationError

from app.db.session import session_scope
from app.models.enums import MENTION_TYPES, PROVENANCE_VALUES
from app.schemas import (
    AIResponseCreate,
    AnalyticsFilter,
    AuditCreate,
    BrandCreate,
    BrandMentionReview,
    CompetitorCreate,
)
from app.services import (
    audit_service,
    detection_service,
    query_service,
    response_service,
)
from app.services.exceptions import BrandSightError


def render(audit_id: int | None, _flt: AnalyticsFilter, _is_demo_audit: bool) -> None:
    st.header("Audit History & Data Quality")

    tab_setup, tab_ingest, tab_review, tab_history = st.tabs(
        ["1. Audit & Entities Setup", "2. Response Entry & CSV Import", "3. Mention Review Queue", "4. Audit History"]
    )

    with tab_setup:
        col_a, col_b = st.columns(2)
        with col_a:
            st.subheader("Create New Audit")
            with st.form("create_audit_form", clear_on_submit=True):
                a_name = st.text_input("Audit Name *")
                a_period = st.text_input("Audit Period (e.g., 2026-Q1)")
                a_desc = st.text_area("Description")
                if st.form_submit_button("Create Audit", type="primary"):
                    try:
                        with session_scope() as session:
                            created = audit_service.create_audit(
                                session,
                                AuditCreate(
                                    name=a_name,
                                    audit_period=a_period or None,
                                    description=a_desc or None,
                                ),
                            )
                        st.success(f"Created audit #{created.id}: {created.name}")
                        st.rerun()
                    except (PydanticValidationError, BrandSightError) as exc:
                        st.error(str(exc))

        with col_b:
            if audit_id is not None:
                st.subheader("Add Target Brand / Competitor")
                with st.form("create_brand_form", clear_on_submit=True):
                    b_name = st.text_input("Target Brand Name *")
                    b_url = st.text_input("Canonical Website URL * (https://...)")
                    b_aliases = st.text_input("Aliases (comma-separated)")
                    b_ind = st.text_input("Industry *", value="B2B SaaS")
                    b_cat = st.text_input("Category *", value="Analytics")
                    b_desc = st.text_area("Product/Service Description")
                    if st.form_submit_button("Add Target Brand"):
                        try:
                            alias_list = [x.strip() for x in b_aliases.split(",") if x.strip()]
                            with session_scope() as session:
                                audit_service.create_brand(
                                    session,
                                    audit_id,
                                    BrandCreate(
                                        name=b_name,
                                        website_url=b_url,
                                        aliases=alias_list,
                                        industry=b_ind,
                                        category=b_cat,
                                        description=b_desc or None,
                                    ),
                                )
                            st.success("Target brand added.")
                            st.rerun()
                        except (PydanticValidationError, BrandSightError) as exc:
                            st.error(str(exc))

                with st.form("create_comp_form", clear_on_submit=True):
                    c_name = st.text_input("Competitor Name *")
                    c_url = st.text_input("Competitor Website (optional, https://...)")
                    c_aliases = st.text_input("Competitor Aliases (comma-separated)")
                    if st.form_submit_button("Add Competitor (2–5 per audit)"):
                        try:
                            alias_list = [x.strip() for x in c_aliases.split(",") if x.strip()]
                            with session_scope() as session:
                                audit_service.create_competitor(
                                    session,
                                    audit_id,
                                    CompetitorCreate(
                                        name=c_name,
                                        website_url=c_url or None,
                                        aliases=alias_list,
                                    ),
                                )
                            st.success("Competitor added.")
                            st.rerun()
                        except (PydanticValidationError, BrandSightError) as exc:
                            st.error(str(exc))

    with tab_ingest:
        if audit_id is None:
            st.info("Create or select an audit first.")
        else:
            with session_scope() as session:
                queries = query_service.list_queries(session, audit_id)
                platforms = response_service.list_platforms(session)
            template_csv = response_service.get_response_csv_template()

            st.download_button(
                "Download Response CSV Template",
                data=template_csv,
                file_name="brandsight_responses_template.csv",
                mime="text/csv",
            )

            col_m, col_u = st.columns(2)
            with col_m:
                st.subheader("Manual Response Entry")
                if not queries:
                    st.warning("Add at least one query in **Search Query Analysis** first.")
                else:
                    with st.form("manual_response_form", clear_on_submit=True):
                        q_map = {q.id: q.query_text for q in queries}
                        p_map = {p.id: p.name for p in platforms}
                        sel_q = st.selectbox("Query *", options=list(q_map.keys()), format_func=lambda i: q_map[i])
                        sel_p = st.selectbox("AI Platform *", options=list(p_map.keys()), format_func=lambda i: p_map[i])
                        model_name = st.text_input("Model Name (optional)")
                        prov = st.selectbox("Provenance *", options=list(PROVENANCE_VALUES))
                        geo = st.text_input("Geography (optional)")
                        resp_text = st.text_area("Full AI Response Text *")
                        if st.form_submit_button("Save Response", type="primary"):
                            try:
                                with session_scope() as session:
                                    response_service.create_response(
                                        session,
                                        audit_id,
                                        AIResponseCreate(
                                            query_id=sel_q,
                                            platform_id=sel_p,
                                            model_name=model_name or None,
                                            response_text=resp_text,
                                            geography=geo or None,
                                            provenance=prov,  # type: ignore[arg-type]
                                            collection_method="manual_entry",
                                        ),
                                    )
                                st.success("Response saved. Click 'Run Analysis Pipeline' in the sidebar to analyze.")
                                st.rerun()
                            except (PydanticValidationError, BrandSightError) as exc:
                                st.error(str(exc))

            with col_u:
                st.subheader("CSV Response Upload")
                up_file = st.file_uploader("Upload Collected Responses CSV", type=["csv"], key="resp_csv_upload")
                if up_file is not None and st.button("Import Responses CSV", type="primary"):
                    try:
                        text = up_file.getvalue().decode("utf-8")
                        with session_scope() as session:
                            res = response_service.import_responses_csv(
                                session, audit_id, text, source_file=up_file.name
                            )
                        st.success(
                            f"Accepted: {res.accepted_rows} | Duplicates skipped: {res.duplicate_rows} | Rejected: {res.rejected_rows}"
                        )
                        if res.errors:
                            st.dataframe(
                                pd.DataFrame([e.model_dump() for e in res.errors]),
                                use_container_width=True,
                                hide_index=True,
                            )
                    except (UnicodeDecodeError, BrandSightError) as exc:
                        st.error(str(exc))

    with tab_review:
        if audit_id is None:
            st.info("Select an audit to inspect uncertain mention detections.")
        else:
            with session_scope() as session:
                queue = detection_service.list_mentions_needing_review(session, audit_id)
            if not queue:
                st.success("No detections currently waiting for human review.")
            else:
                for m in queue:
                    with st.expander(f"Mention #{m.id}: '{m.matched_text}' -> {m.mention_type} (conf={m.confidence})"):
                        st.write(f"Snippet: {m.snippet}")
                        with st.form(f"review_m_{m.id}"):
                            new_type = st.selectbox(
                                "Classification",
                                options=list(MENTION_TYPES),
                                index=list(MENTION_TYPES).index(m.mention_type),
                                key=f"m_type_{m.id}",
                            )
                            notes = st.text_input("Review Notes", key=f"m_notes_{m.id}")
                            if st.form_submit_button("Confirm Classification"):
                                with session_scope() as session:
                                    detection_service.review_mention(
                                        session,
                                        m.id,
                                        BrandMentionReview(
                                            mention_type=new_type,  # type: ignore[arg-type]
                                            review_notes=notes or None,
                                        ),
                                    )
                                st.success("Review saved.")
                                st.rerun()

    with tab_history:
        with session_scope() as session:
            all_audits = audit_service.list_audits(session, include_archived=True)
            rows = []
            for a in all_audits:
                resps = response_service.list_responses(session, a.id)
                prov_set = sorted({r.provenance for r in resps})
                rows.append(
                    {
                        "ID": a.id,
                        "Audit Name": a.name,
                        "Status": a.status,
                        "Period": a.audit_period or "",
                        "Demo": "Yes [DEMO]" if a.is_demo else "No",
                        "Responses (n)": len(resps),
                        "Provenance": ", ".join(prov_set) if prov_set else "None",
                        "Created (UTC)": a.created_at.strftime("%Y-%m-%d %H:%M"),
                    }
                )
        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("No audits recorded yet.")
