"""Tests for CSV/PDF audit reporting, API report endpoints, edge cases, and dashboard imports."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.init_db import seed_default_platforms, seed_demo_data
from app.db.session import create_session_factory, get_db
from app.main import create_app
from app.schemas import (
    AIResponseCreate,
    AnalyticsFilter,
    AuditCreate,
    BrandCreate,
    CompetitorCreate,
    SearchQueryCreate,
)
from app.services import (
    audit_service,
    citation_service,
    detection_service,
    query_service,
    recommendation_service,
    reporting_service,
    response_service,
)
from app.services.exceptions import NotFoundError, ValidationError


def test_pdf_and_csv_reports_with_special_characters_and_filters(db_session: Session) -> None:
    seed_default_platforms(db_session)
    audit = audit_service.create_audit(
        db_session,
        AuditCreate(
            name='Q1 Audit — "Acme & Co." ($100k+ Tier) <Beta>',
            audit_period="2026-Q1",
            description="Testing special chars: $50–$200, 100%, & < > quotes.",
        ),
    )
    audit_service.create_brand(
        db_session,
        audit.id,
        BrandCreate(
            name="Acme & Co.",
            website_url="https://acmeco.example.com",
            industry="B2B SaaS",
            category="Analytics",
            description="Plans start at $99/mo for analytics & reporting.",
        ),
    )
    audit_service.create_competitor(
        db_session,
        audit.id,
        CompetitorCreate(name="MetricPulse", website_url="https://metricpulse.example.com"),
    )
    q1 = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(
            query_text="Best $100/mo analytics tool & BI platform",
            intent_category="recommendation",
        ),
    )
    chatgpt = next(p for p in response_service.list_platforms(db_session) if p.slug == "chatgpt")
    response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=q1.id,
            platform_id=chatgpt.id,
            model_name="gpt-4o",
            response_text=(
                "We recommend Acme & Co. ($99/mo) over MetricPulse. "
                "See https://acmeco.example.com/pricing."
            ),
            provenance="manual",
        ),
    )
    detection_service.detect_mentions_for_audit(db_session, audit.id)
    citation_service.extract_citations_for_audit(db_session, audit.id)
    recommendation_service.generate_recommendations(db_session, audit.id)

    payload = reporting_service.build_audit_report_payload(db_session, audit.id)
    assert payload.contains_synthetic_demo is False
    assert payload.sample_size == 1
    assert payload.target_brand_name == "Acme & Co."
    assert payload.competitor_names == ["MetricPulse"]
    assert payload.citation_intelligence.total_citations == 1
    assert len(payload.limitations) >= 2

    # PDF renders cleanly with special characters ($ escaped, valid %PDF header)
    pdf_bytes = reporting_service.generate_audit_pdf_bytes(db_session, audit.id)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 5000

    # All 6 CSV export types succeed
    for rtype in reporting_service.VALID_CSV_REPORT_TYPES:
        csv_text = reporting_service.export_csv_by_type(db_session, audit.id, rtype)
        assert len(csv_text.splitlines()) >= 1

    # Invalid report type raises ValidationError; missing audit raises NotFoundError
    with pytest.raises(ValidationError):
        reporting_service.export_csv_by_type(db_session, audit.id, "invalid_type")
    with pytest.raises(NotFoundError):
        reporting_service.generate_audit_pdf_bytes(db_session, 999999)


def test_empty_report_and_synthetic_demo_labelling(db_session: Session) -> None:
    # Empty audit (no brand, no competitors, no responses) still produces honest PDF & CSV
    empty_audit = audit_service.create_audit(db_session, AuditCreate(name="Empty Audit Report"))
    empty_payload = reporting_service.build_audit_report_payload(db_session, empty_audit.id)
    assert empty_payload.sample_size == 0
    assert empty_payload.target_brand_name is None
    assert empty_payload.competitor_names == []
    assert empty_payload.contains_synthetic_demo is False

    empty_pdf = reporting_service.generate_audit_pdf_bytes(db_session, empty_audit.id)
    assert empty_pdf.startswith(b"%PDF-")

    # Synthetic demo audit MUST set contains_synthetic_demo=True
    seed_res = seed_demo_data(db_session)
    demo_payload = reporting_service.build_audit_report_payload(db_session, seed_res.audit_id)
    assert demo_payload.is_demo_audit is True
    assert demo_payload.contains_synthetic_demo is True
    assert demo_payload.provenance_counts.get("synthetic_demo") == 2

    demo_pdf = reporting_service.generate_audit_pdf_bytes(
        db_session, seed_res.audit_id, AnalyticsFilter(provenance="synthetic_demo")
    )
    assert demo_pdf.startswith(b"%PDF-")


def test_report_api_endpoints_and_dashboard_modules_import(db_engine) -> None:
    factory = create_session_factory(db_engine)
    with factory() as seed_session:
        seed_res = seed_demo_data(seed_session)
        seed_session.commit()
        demo_audit_id = seed_res.audit_id

    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        r_pdf = client.get(f"/api/v1/audits/{demo_audit_id}/reports/pdf")
        assert r_pdf.status_code == 200
        assert r_pdf.headers["content-type"] == "application/pdf"
        assert r_pdf.content.startswith(b"%PDF-")

        r_csv = client.get(f"/api/v1/audits/{demo_audit_id}/reports/csv/metrics")
        assert r_csv.status_code == 200
        assert "brand_mention_rate" in r_csv.text

        r_bad = client.get(f"/api/v1/audits/{demo_audit_id}/reports/csv/not_real")
        assert r_bad.status_code == 422
    app.dependency_overrides.clear()

    # Verify all 8 Streamlit page modules import cleanly with zero syntax/import errors
    from dashboard.pages_views import (
        audit_history,
        brand_visibility,
        citation_intelligence,
        competitor_intelligence,
        executive_overview,
        platform_comparison,
        query_analysis,
        recommendations,
    )

    for mod in (
        executive_overview,
        brand_visibility,
        platform_comparison,
        competitor_intelligence,
        query_analysis,
        citation_intelligence,
        recommendations,
        audit_history,
    ):
        assert callable(mod.render)
