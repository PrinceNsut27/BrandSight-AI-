"""Unit tests for Competitor Intelligence, Visibility Gaps, and Citation Intelligence."""

from sqlalchemy.orm import Session

from app.db.init_db import seed_default_platforms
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
    competitor_service,
    detection_service,
    query_service,
    response_service,
)


def test_competitor_intelligence_matrix_gaps_and_comparability_warnings(
    db_session: Session,
) -> None:
    seed_default_platforms(db_session)
    audit = audit_service.create_audit(db_session, AuditCreate(name="Competitor Intel Audit"))
    audit_service.create_brand(
        db_session,
        audit.id,
        BrandCreate(
            name="Acme Analytics",
            website_url="https://acmeanalytics.com",
            industry="B2B SaaS",
            category="Analytics",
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
        SearchQueryCreate(query_text="Best SaaS analytics", intent_category="recommendation"),
    )
    q2 = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(query_text="Top BI tools for agencies", intent_category="commercial_investigation"),
    )

    platforms = {p.slug: p for p in response_service.list_platforms(db_session)}
    chatgpt = platforms["chatgpt"]
    perplexity = platforms["perplexity"]

    # ChatGPT covers Q1 and Q2 (2 responses); Perplexity covers Q2 only (1 response -> uneven coverage)
    response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=q1.id,
            platform_id=chatgpt.id,
            response_text="We recommend Acme Analytics as the top choice over MetricPulse.",
            provenance="manual",
            collection_method="manual_entry",
        ),
    )
    response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=q2.id,
            platform_id=chatgpt.id,
            response_text="MetricPulse is recommended for agencies, alongside InsightGrid.",
            provenance="manual",
            collection_method="csv_import",
        ),
    )
    response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=q2.id,
            platform_id=perplexity.id,
            response_text="InsightGrid is a strong agency option.",
            provenance="synthetic_demo",
            collection_method="csv_import",
        ),
    )

    detection_service.detect_mentions_for_audit(db_session, audit.id)
    report = competitor_service.analyze_competitors(db_session, audit.id)

    assert report.sample_size == 3
    assert report.target_brand_name == "Acme Analytics"
    assert len(report.benchmarks) == 3

    bench_map = {b.entity_name: b for b in report.benchmarks}
    assert bench_map["Acme Analytics"].mention_rate == 33.33
    assert bench_map["MetricPulse"].mention_rate == 66.67
    assert bench_map["InsightGrid"].mention_rate == 66.67

    # Visibility gap: Q2 has MetricPulse & InsightGrid, and Acme Analytics is absent
    assert len(report.visibility_gaps) == 1
    gap = report.visibility_gaps[0]
    assert gap.query_id == q2.id
    assert gap.competitors_present == ["InsightGrid", "MetricPulse"]
    assert gap.platforms == ["ChatGPT", "Perplexity"]

    # Platform & intent comparisons exist with exact sample sizes
    assert {p.slice_label: p.sample_size for p in report.platform_comparison} == {
        "ChatGPT": 2,
        "Perplexity": 1,
    }
    assert {i.slice_label: i.sample_size for i in report.intent_comparison} == {
        "commercial_investigation": 2,
        "recommendation": 1,
    }

    # Comparability warnings catch small sample, mixed provenance, mixed collection methods, and uneven platform coverage
    joined_warnings = " ".join(report.comparability_warnings).lower()
    assert "small sample size" in joined_warnings
    assert "multiple provenance" in joined_warnings
    assert "multiple collection methods" in joined_warnings
    assert "uneven platform sample sizes" in joined_warnings


def test_citation_extraction_dedup_malformed_urls_and_domain_analytics(
    db_session: Session,
) -> None:
    seed_default_platforms(db_session)
    audit = audit_service.create_audit(db_session, AuditCreate(name="Citation Intel Audit"))
    audit_service.create_brand(
        db_session,
        audit.id,
        BrandCreate(
            name="Acme Analytics",
            website_url="https://acmeanalytics.com",
            industry="B2B SaaS",
            category="Analytics",
        ),
    )
    audit_service.create_competitor(
        db_session,
        audit.id,
        CompetitorCreate(name="MetricPulse", website_url="https://metricpulse.com"),
    )

    q1 = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(query_text="Best analytics docs", intent_category="informational"),
    )
    q2 = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(query_text="Compare analytics reviews", intent_category="comparison"),
    )

    platforms = {p.slug: p for p in response_service.list_platforms(db_session)}
    chatgpt = platforms["chatgpt"]
    perplexity = platforms["perplexity"]

    # R1: duplicate URL (with fragment & trailing slash), two distinct URLs on same domain, plus malformed URL
    response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=q1.id,
            platform_id=chatgpt.id,
            response_text=(
                "Acme Analytics docs: https://acmeanalytics.com/docs/ "
                "and again https://acmeanalytics.com/docs#section1. "
                "Also see https://acmeanalytics.com/pricing. "
                "Broken link: https://not_a_valid_host/page and http://localhost/test."
            ),
            provenance="manual",
        ),
    )
    # R2: review site + competitor owned + community URL
    response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=q2.id,
            platform_id=perplexity.id,
            response_text=(
                "Compare Acme Analytics vs MetricPulse on https://www.g2.com/compare/acme-vs-mp, "
                "https://metricpulse.com/features, and https://www.reddit.com/r/saas/comments/abc."
            ),
            provenance="manual",
        ),
    )

    detection_service.detect_mentions_for_audit(db_session, audit.id)
    ext = citation_service.extract_citations_for_audit(db_session, audit.id)
    assert ext.responses_processed == 2
    assert ext.citations_extracted == 5  # 2 from R1 + 3 from R2
    assert ext.duplicate_urls_skipped == 1  # acmeanalytics.com/docs#section1
    assert ext.malformed_urls_ignored == 2  # not_a_valid_host and localhost

    report = citation_service.analyze_citations(db_session, audit.id)
    assert report.sample_size == 2
    assert report.responses_with_citations == 2
    assert report.total_citations == 5
    assert report.citations_per_response == 2.5

    domain_map = {d.domain: d for d in report.by_domain}
    assert domain_map["acmeanalytics.com"].total_citations == 2
    assert domain_map["acmeanalytics.com"].distinct_responses == 1
    assert domain_map["acmeanalytics.com"].citation_share_pct == 40.0
    assert domain_map["acmeanalytics.com"].source_type_inferred == "inferred:brand_owned"
    assert "Acme Analytics" in domain_map["acmeanalytics.com"].associated_entities

    assert domain_map["metricpulse.com"].source_type_inferred == "inferred:competitor_owned"
    assert domain_map["g2.com"].source_type_inferred == "inferred:review_or_directory"
    assert domain_map["reddit.com"].source_type_inferred == "inferred:community_or_ugc"

    # Filtered citation analysis (Perplexity only -> 3 citations / 1 response = 3.0)
    perp_report = citation_service.analyze_citations(
        db_session, audit.id, AnalyticsFilter(platform_id=perplexity.id)
    )
    assert perp_report.sample_size == 1
    assert perp_report.total_citations == 3
    assert perp_report.citations_per_response == 3.0
