"""Page 7: GEO/AEO Recommendations."""

from __future__ import annotations

import streamlit as st

from app.db.session import session_scope
from app.models.enums import PRIORITY_VALUES, RECOMMENDATION_STATUSES
from app.schemas import AnalyticsFilter, RecommendationUpdate
from app.services import recommendation_service
from app.services.exceptions import BrandSightError


def render(audit_id: int, flt: AnalyticsFilter, is_demo_audit: bool) -> None:
    st.header("GEO/AEO Recommendations")

    if is_demo_audit:
        st.warning("Demo audit active: recommendations reflect synthetic_demo evidence only.")

    col1, col2, col3 = st.columns([1.2, 1, 1])
    if col1.button("Generate / Refresh Recommendations", type="primary", use_container_width=True):
        with st.spinner("Generating evidence-linked recommendations..."):
            with session_scope() as session:
                created = recommendation_service.generate_recommendations(session, audit_id, flt)
        st.success(f"Generated {len(created)} recommendation(s) from stored audit evidence.")
        st.rerun()

    priority_filter = col2.selectbox("Priority", ["All", *PRIORITY_VALUES])
    status_filter = col3.selectbox("Status", ["All", *RECOMMENDATION_STATUSES])

    with session_scope() as session:
        recs = recommendation_service.list_recommendations(
            session,
            audit_id,
            priority=None if priority_filter == "All" else priority_filter,
            status=None if status_filter == "All" else status_filter,
        )
        rec_csv = recommendation_service.export_recommendations_csv(session, audit_id)

    st.download_button(
        "Export Active Recommendations CSV",
        data=rec_csv,
        file_name=f"audit_{audit_id}_recommendations.csv",
        mime="text/csv",
    )

    if not recs:
        st.info("No recommendations found. Click **Generate / Refresh Recommendations** after running analysis.")
        return

    for rec in recs:
        badge = f"[{rec.priority.upper()} | {rec.evidence_strength} evidence | {rec.status}]"
        with st.expander(f"{badge} {rec.title}", expanded=(rec.status == "open")):
            st.markdown(f"**Observed Issue:** {rec.issue_summary}")
            st.markdown(f"**Recommended Action:** {rec.recommended_action}")
            st.markdown(f"**Business Relevance:** {rec.business_relevance}")
            st.markdown(f"**Suggested Future Metric:** `{rec.target_metric}`")
            st.json(rec.evidence_json)

            with st.form(f"rec_form_{rec.id}"):
                new_status = st.selectbox(
                    "Status",
                    options=list(RECOMMENDATION_STATUSES),
                    index=list(RECOMMENDATION_STATUSES).index(rec.status),
                    key=f"rec_status_{rec.id}",
                )
                new_priority = st.selectbox(
                    "Priority",
                    options=list(PRIORITY_VALUES),
                    index=list(PRIORITY_VALUES).index(rec.priority),
                    key=f"rec_prio_{rec.id}",
                )
                new_notes = st.text_area(
                    "Review Notes", value=rec.review_notes or "", key=f"rec_notes_{rec.id}"
                )
                c_save, c_dismiss = st.columns(2)
                if c_save.form_submit_button("Save Review", use_container_width=True):
                    try:
                        with session_scope() as session:
                            recommendation_service.update_recommendation(
                                session,
                                rec.id,
                                RecommendationUpdate(
                                    status=new_status,  # type: ignore[arg-type]
                                    priority=new_priority,  # type: ignore[arg-type]
                                    review_notes=new_notes or None,
                                ),
                            )
                        st.success("Recommendation updated.")
                        st.rerun()
                    except BrandSightError as exc:
                        st.error(str(exc))
                if c_dismiss.form_submit_button("Dismiss", use_container_width=True):
                    with session_scope() as session:
                        recommendation_service.dismiss_recommendation(
                            session, rec.id, review_notes=new_notes or "Dismissed in dashboard"
                        )
                    st.info("Recommendation dismissed.")
                    st.rerun()
