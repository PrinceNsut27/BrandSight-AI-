"""Unit tests for the Evidence-Linked GEO/AEO Recommendation Engine."""

import pytest
from sqlalchemy.orm import Session

from app.db.init_db import seed_default_platforms
from app.schemas import (
    AIResponseCreate,
    AuditCreate,
    BrandCreate,
    CompetitorCreate,
    RecommendationCreate,
    RecommendationUpdate,
    SearchQueryCreate,
)
from app.services import (
    audit_service,
    citation_service,
    detection_service,
    query_service,
    recommendation_service,
    response_service,
)
from app.services.exceptions import ValidationError


def test_recommendation_generation_review_edit_dismiss_and_export(db_session: Session) -> None:
    seed_default_platforms(db_session)
    audit = audit_service.create_audit(db_session, AuditCreate(name="GEO Recommendations Audit"))
    # Intentionally short description & no aliases to trigger profile-standardization recommendation
    brand = audit_service.create_brand(
        db_session,
        audit.id,
        BrandCreate(
            name="Acme Analytics",
            website_url="https://acmeanalytics.com",
            industry="B2B SaaS",
            category="Analytics",
            description="Short desc.",
        ),
    )
    audit_service.create_competitor(
        db_session,
        audit.id,
        CompetitorCreate(name="MetricPulse", website_url="https://metricpulse.com"),
    )
    audit_service.create_competitor(
        db_session,
        audit.id,
        CompetitorCreate(name="InsightGrid", website_url="https://insightgrid.com"),
    )

    q1 = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(query_text="Best analytics tool for agencies", intent_category="recommendation"),
    )
    q2 = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(query_text="Compare Acme Analytics vs MetricPulse", intent_category="comparison"),
    )

    chatgpt = next(p for p in response_service.list_platforms(db_session) if p.slug == "chatgpt")

    # R1: competitor appears, target brand absent (gap) + brand-only citation (no 3rd-party reviews)
    response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=q1.id,
            platform_id=chatgpt.id,
            response_text="MetricPulse and InsightGrid are recommended. See https://metricpulse.com/guide.",
            provenance="manual",
        ),
    )
    # R2: negative/cautionary framing for Acme Analytics
    response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=q2.id,
            platform_id=chatgpt.id,
            response_text="I would not recommend Acme Analytics because it is overpriced.",
            provenance="manual",
        ),
    )

    detection_service.detect_mentions_for_audit(db_session, audit.id)
    citation_service.extract_citations_for_audit(db_session, audit.id)

    recs = recommendation_service.generate_recommendations(db_session, audit.id)
    assert len(recs) >= 4
    titles = [r.title.lower() for r in recs]
    assert any("competitor visibility gaps" in t for t in titles)
    assert any("brand entity profile" in t for t in titles)
    assert any("third-party" in t for t in titles)
    assert any("cautionary" in t for t in titles)

    # All generated recommendations must have valid priority, evidence_strength, and evidence_json
    for r in recs:
        assert r.priority in {"high", "medium", "low"}
        assert r.evidence_strength == "preliminary"  # n=2 (<3)
        assert isinstance(r.evidence_json, dict) and len(r.evidence_json) > 0
        assert "guarantee" not in r.recommended_action.lower()

    # Edit one recommendation and accept it
    first = recs[0]
    edited = recommendation_service.update_recommendation(
        db_session,
        first.id,
        RecommendationUpdate(
            priority="High",
            status="accepted",
            review_notes="Prioritized for Q2 sprint.",
        ),
    )
    assert edited.status == "accepted"
    assert edited.review_notes == "Prioritized for Q2 sprint."

    # Dismiss another recommendation
    second = recs[1]
    dismissed = recommendation_service.dismiss_recommendation(
        db_session, second.id, review_notes="Already scheduled separately."
    )
    assert dismissed.status == "dismissed"

    # CSV export excludes dismissed by default
    csv_out = recommendation_service.export_recommendations_csv(db_session, audit.id)
    assert edited.title in csv_out
    assert dismissed.title not in csv_out

    # Re-running generate_recommendations preserves accepted/dismissed rows without duplicating titles
    before_count = len(recommendation_service.list_recommendations(db_session, audit.id))
    recommendation_service.generate_recommendations(db_session, audit.id, preserve_reviewed=True)
    after_recs = recommendation_service.list_recommendations(db_session, audit.id)
    assert len(after_recs) == before_count
    assert any(r.id == edited.id and r.status == "accepted" for r in after_recs)
    assert any(r.id == dismissed.id and r.status == "dismissed" for r in after_recs)
    assert len({r.title for r in after_recs}) == len(after_recs)


def test_recommendation_evidence_reference_validation_rejects_missing_or_cross_audit_ids(
    db_session: Session,
) -> None:
    audit_1 = audit_service.create_audit(db_session, AuditCreate(name="Audit 1"))
    audit_2 = audit_service.create_audit(db_session, AuditCreate(name="Audit 2"))
    q_other = query_service.create_query(
        db_session,
        audit_2.id,
        SearchQueryCreate(query_text="Query in audit 2", intent_category="informational"),
    )

    # Missing query_id rejected
    with pytest.raises(ValidationError):
        recommendation_service.create_recommendation(
            db_session,
            audit_1.id,
            RecommendationCreate(
                title="Bad reference test",
                issue_summary="Testing invalid query id",
                recommended_action="Add FAQ page",
                business_relevance="Improves clarity",
                target_metric="query_coverage",
                evidence_json={"query_ids": [99999]},
            ),
        )

    # Cross-audit query_id rejected
    with pytest.raises(ValidationError):
        recommendation_service.create_recommendation(
            db_session,
            audit_1.id,
            RecommendationCreate(
                title="Cross-audit reference test",
                issue_summary="Testing cross-audit query id",
                recommended_action="Add FAQ page",
                business_relevance="Improves clarity",
                target_metric="query_coverage",
                evidence_json={"query_ids": [q_other.id]},
            ),
        )
