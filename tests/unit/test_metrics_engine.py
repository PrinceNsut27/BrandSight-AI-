"""Hand-calculated unit tests for the BrandSight AI Visibility Metrics Engine."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.init_db import seed_default_platforms
from app.models import VisibilityMetric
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
    metrics_service,
    query_service,
    response_service,
)


def _build_hand_calculated_dataset(db_session: Session):
    """Build a deterministic 4-response, 3-query dataset with independently verified values.

    Setup:
    - Target Brand: Acme Analytics
    - Competitor A: MetricPulse
    - Competitor B: InsightGrid
    - Queries:
      Q1 (recommendation) -> R1 (ChatGPT, 2026-03-01): recommends Acme Analytics (mentioned twice!) + cites 2 URLs
      Q1 (recommendation) -> R2 (Perplexity, 2026-03-05): mentions MetricPulse + InsightGrid, NO Acme + cites 1 URL
      Q2 (comparison)     -> R3 (ChatGPT, 2026-03-10): compares Acme Analytics vs MetricPulse + cites 1 URL
      Q3 (informational)  -> R4 (Perplexity, 2026-03-15): mentions InsightGrid only, NO Acme, NO URLs

    Hand-calculated expected values (all 4 responses, 3 distinct queries):
    - brand_mention_rate: 2 / 4 = 50.0% (R1 deduplicated to 1 + R3 = 2)
    - brand_recommendation_rate: 1 / 4 = 25.0% (R1 only)
    - competitor_mention_rate:
        MetricPulse: 2 / 4 = 50.0% (R2, R3)
        InsightGrid: 2 / 4 = 50.0% (R2, R4)
    - share_of_ai_voice (total distinct entity-response appearances = 2 + 2 + 2 = 6):
        Acme Analytics: 2 / 6 = 33.33%
        MetricPulse:    2 / 6 = 33.33%
        InsightGrid:    2 / 6 = 33.33%
    - query_coverage: 2 / 3 = 66.67% (Q1 covered via R1, Q2 covered via R3; Q3 uncovered)
    - citation_frequency: (2 + 1 + 1 + 0) / 4 = 4 / 4 = 1.0 citations/response
    """
    seed_default_platforms(db_session)
    audit = audit_service.create_audit(db_session, AuditCreate(name="Hand-Calculated Metrics Audit"))
    brand = audit_service.create_brand(
        db_session,
        audit.id,
        BrandCreate(
            name="Acme Analytics",
            website_url="https://acmeanalytics.com",
            industry="B2B SaaS",
            category="Analytics",
        ),
    )
    comp_a = audit_service.create_competitor(
        db_session,
        audit.id,
        CompetitorCreate(name="MetricPulse", website_url="https://metricpulse.com"),
    )
    comp_b = audit_service.create_competitor(
        db_session,
        audit.id,
        CompetitorCreate(name="InsightGrid", website_url="https://insightgrid.com"),
    )

    q1 = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(query_text="Best B2B analytics tool", intent_category="recommendation"),
    )
    q2 = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(query_text="Acme Analytics vs MetricPulse", intent_category="comparison"),
    )
    q3 = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(query_text="What is B2B attribution", intent_category="informational"),
    )

    platforms = {p.slug: p for p in response_service.list_platforms(db_session)}
    chatgpt = platforms["chatgpt"]
    perplexity = platforms["perplexity"]

    # R1: Acme mentioned twice + explicitly recommended + 2 unique URLs
    response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=q1.id,
            platform_id=chatgpt.id,
            response_text=(
                "We strongly recommend Acme Analytics as the top choice. "
                "Acme Analytics also has great docs at https://acmeanalytics.com/docs "
                "and reviews at https://www.g2.com/products/acme."
            ),
            collected_at=datetime(2026, 3, 1, 10, 0, tzinfo=timezone.utc),
            provenance="manual",
        ),
    )
    # R2: MetricPulse & InsightGrid mentioned, no Acme, 1 URL
    response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=q1.id,
            platform_id=perplexity.id,
            response_text=(
                "MetricPulse and InsightGrid are notable platforms. "
                "See https://metricpulse.com/guide for details."
            ),
            collected_at=datetime(2026, 3, 5, 10, 0, tzinfo=timezone.utc),
            provenance="manual",
        ),
    )
    # R3: Comparison Acme vs MetricPulse, 1 URL
    response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=q2.id,
            platform_id=chatgpt.id,
            response_text=(
                "Acme Analytics vs MetricPulse comes down to reporting depth. "
                "Discussion: https://www.reddit.com/r/analytics/comments/123"
            ),
            collected_at=datetime(2026, 3, 10, 10, 0, tzinfo=timezone.utc),
            provenance="manual",
        ),
    )
    # R4: InsightGrid only, no citations
    response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=q3.id,
            platform_id=perplexity.id,
            response_text="InsightGrid publishes educational guides on attribution.",
            collected_at=datetime(2026, 3, 15, 10, 0, tzinfo=timezone.utc),
            provenance="manual",
        ),
    )

    detection_service.detect_mentions_for_audit(db_session, audit.id)
    citation_service.extract_citations_for_audit(db_session, audit.id)
    return audit, brand, comp_a, comp_b, chatgpt, perplexity


def test_all_six_metrics_match_hand_calculated_values(db_session: Session) -> None:
    audit, brand, comp_a, comp_b, _chatgpt, _perplexity = _build_hand_calculated_dataset(db_session)

    summary = metrics_service.calculate_visibility_metrics(db_session, audit.id)
    assert summary.sample_size == 4
    assert summary.distinct_queries_in_scope == 3
    assert summary.provenance_scope == "manual"

    # 1. Brand Mention Rate: 2 / 4 = 50.0%
    assert summary.brand_mention_rate is not None
    assert summary.brand_mention_rate.numerator == 2.0
    assert summary.brand_mention_rate.denominator == 4.0
    assert summary.brand_mention_rate.value == 50.0
    assert summary.brand_mention_rate.counting_unit == "responses"

    # 2. Brand Recommendation Rate: 1 / 4 = 25.0%
    assert summary.brand_recommendation_rate is not None
    assert summary.brand_recommendation_rate.numerator == 1.0
    assert summary.brand_recommendation_rate.denominator == 4.0
    assert summary.brand_recommendation_rate.value == 25.0

    # 3. Competitor Mention Rates: 2/4 = 50.0% each
    comp_rates = {m.entity_id: m for m in summary.competitor_mention_rates}
    assert comp_rates[comp_a.id].value == 50.0
    assert comp_rates[comp_b.id].value == 50.0

    # 4. Share of AI Voice: 2/6 = 33.33% each
    sov_by_name = {m.entity_name: m for m in summary.share_of_ai_voice}
    assert sov_by_name[brand.name].value == 33.33
    assert sov_by_name[comp_a.name].value == 33.33
    assert sov_by_name[comp_b.name].value == 33.33

    # 5. Query Coverage: 2 / 3 = 66.67%
    assert summary.query_coverage is not None
    assert summary.query_coverage.numerator == 2.0
    assert summary.query_coverage.denominator == 3.0
    assert summary.query_coverage.value == 66.67
    assert summary.query_coverage.counting_unit == "queries"

    # 6. Citation Frequency: 4 / 4 = 1.0
    assert summary.citation_frequency.numerator == 4.0
    assert summary.citation_frequency.denominator == 4.0
    assert summary.citation_frequency.value == 1.0

    # Persistence snapshot writes all calculated rows
    persisted = metrics_service.persist_visibility_metrics(db_session, audit.id)
    assert len(persisted) == 9  # 1 bm + 1 br + 2 cm + 3 sov + 1 qc + 1 cf
    stored = db_session.scalars(select(VisibilityMetric).where(VisibilityMetric.audit_id == audit.id)).all()
    assert len(stored) == 9


def test_metrics_filters_platform_intent_date_and_zero_denominator(db_session: Session) -> None:
    audit, _brand, _ca, _cb, chatgpt, _perplexity = _build_hand_calculated_dataset(db_session)

    # Filter to ChatGPT only (R1 and R3 -> Acme in 2/2 = 100%, recommended in 1/2 = 50%, citations 3/2 = 1.5)
    chatgpt_summary = metrics_service.calculate_visibility_metrics(
        db_session, audit.id, AnalyticsFilter(platform_id=chatgpt.id)
    )
    assert chatgpt_summary.sample_size == 2
    assert chatgpt_summary.brand_mention_rate.value == 100.0
    assert chatgpt_summary.brand_recommendation_rate.value == 50.0
    assert chatgpt_summary.citation_frequency.value == 1.5

    # Filter by intent_category='recommendation' (R1 and R2 -> Acme 1/2 = 50%, citations 3/2 = 1.5)
    rec_summary = metrics_service.calculate_visibility_metrics(
        db_session, audit.id, AnalyticsFilter(intent_category="recommendation")
    )
    assert rec_summary.sample_size == 2
    assert rec_summary.brand_mention_rate.value == 50.0
    assert rec_summary.query_coverage.value == 100.0  # 1/1 query covered

    # Filter by date range (only R3 and R4: 2026-03-08 .. 2026-03-20)
    date_summary = metrics_service.calculate_visibility_metrics(
        db_session,
        audit.id,
        AnalyticsFilter(
            date_from=datetime(2026, 3, 8, tzinfo=timezone.utc),
            date_to=datetime(2026, 3, 20, tzinfo=timezone.utc),
        ),
    )
    assert date_summary.sample_size == 2
    assert date_summary.brand_mention_rate.value == 50.0
    assert date_summary.brand_recommendation_rate.value == 0.0

    # Zero-denominator filter (no transactional queries exist)
    empty_summary = metrics_service.calculate_visibility_metrics(
        db_session, audit.id, AnalyticsFilter(intent_category="transactional")
    )
    assert empty_summary.sample_size == 0
    assert empty_summary.brand_mention_rate.is_defined is False
    assert empty_summary.brand_mention_rate.value == 0.0
    assert empty_summary.query_coverage.is_defined is False
    assert empty_summary.citation_frequency.is_defined is False
    assert any("denominator = 0" in c for c in empty_summary.caveats)


def test_metrics_with_empty_audit_and_no_competitors(db_session: Session) -> None:
    audit = audit_service.create_audit(db_session, AuditCreate(name="Empty Audit"))
    audit_service.create_brand(
        db_session,
        audit.id,
        BrandCreate(
            name="Solo Brand",
            website_url="https://solobrand.example.com",
            industry="SaaS",
            category="Tools",
        ),
    )

    summary = metrics_service.calculate_visibility_metrics(db_session, audit.id)
    assert summary.sample_size == 0
    assert summary.competitor_mention_rates == []
    assert summary.brand_mention_rate.value == 0.0
    assert summary.brand_mention_rate.is_defined is False
