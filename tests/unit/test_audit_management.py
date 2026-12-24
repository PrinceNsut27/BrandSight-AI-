"""Unit tests for Audit, Brand, and Competitor management services."""

import pytest
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.orm import Session

from app.models import AIPlatform, AIResponse, BrandMention, SearchQuery, compute_response_hash
from app.schemas import (
    AuditCreate,
    AuditUpdate,
    BrandCreate,
    BrandUpdate,
    CompetitorCreate,
    CompetitorUpdate,
)
from app.services import audit_service
from app.services.exceptions import (
    BusinessRuleError,
    DuplicateError,
    NotFoundError,
    ValidationError,
)


def test_audit_crud_and_safe_archive(db_session: Session) -> None:
    created = audit_service.create_audit(
        db_session,
        AuditCreate(
            name="  Q1 2026 SaaS Visibility Audit  ",
            description="Baseline audit",
            audit_period="2026-Q1",
        ),
    )
    assert created.name == "Q1 2026 SaaS Visibility Audit"
    assert created.audit_period == "2026-Q1"
    assert created.status == "active"

    fetched = audit_service.get_audit(db_session, created.id)
    assert fetched.id == created.id

    updated = audit_service.update_audit(
        db_session,
        created.id,
        AuditUpdate(name="Q1 2026 SaaS Audit (Revised)", status="completed"),
    )
    assert updated.name == "Q1 2026 SaaS Audit (Revised)"
    assert updated.status == "completed"

    # Attach a brand, then archive audit and confirm child brand is preserved
    brand = audit_service.create_brand(
        db_session,
        created.id,
        BrandCreate(
            name="Acme Analytics",
            website_url="https://acmeanalytics.example.com/",
            aliases=["Acme", "acme", "Acme BI"],
            industry="B2B SaaS",
            category="Analytics",
            geography="North America",
            target_audience="Mid-market marketing teams",
            description="Marketing analytics platform.",
        ),
    )
    archived = audit_service.archive_audit(db_session, created.id)
    assert archived.status == "archived"

    # Default list excludes archived; include_archived=True includes it
    assert audit_service.list_audits(db_session) == []
    assert len(audit_service.list_audits(db_session, include_archived=True)) == 1
    # Related brand is not orphaned or deleted
    assert audit_service.get_brand(db_session, brand.id).audit_id == created.id


def test_audit_validation_and_not_found(db_session: Session) -> None:
    with pytest.raises(PydanticValidationError):
        AuditCreate(name="   ")

    with pytest.raises(NotFoundError):
        audit_service.get_audit(db_session, 99999)

    with pytest.raises(ValidationError):
        audit_service.list_audits(db_session, status="nonexistent_status")


def test_brand_validation_url_aliases_duplicates_and_archive(db_session: Session) -> None:
    audit = audit_service.create_audit(db_session, AuditCreate(name="Brand Test Audit"))

    # Invalid URLs must fail validation
    for bad_url in ("acmeanalytics.com", "ftp://example.com", "https://localhost", "https://bad_domain"):
        with pytest.raises(PydanticValidationError):
            BrandCreate(
                name="Acme",
                website_url=bad_url,
                industry="SaaS",
                category="Analytics",
            )

    brand = audit_service.create_brand(
        db_session,
        audit.id,
        BrandCreate(
            name="Acme Analytics",
            website_url="HTTPS://Sub.AcmeAnalytics.Example.com/product/",
            aliases=["Acme", "  acme  ", "Acme BI", ""],
            industry="B2B SaaS",
            category="Analytics",
            geography="Global",
            target_audience="Growth Managers",
            description="Self-serve B2B analytics.",
        ),
    )
    assert brand.website_url == "https://sub.acmeanalytics.example.com/product"
    assert brand.domain == "example.com"
    assert brand.aliases_json == ["Acme", "Acme BI"]

    # Case-insensitive duplicate brand in same audit is rejected
    with pytest.raises(DuplicateError):
        audit_service.create_brand(
            db_session,
            audit.id,
            BrandCreate(
                name="  acme   analytics ",
                website_url="https://other.example.com",
                industry="SaaS",
                category="Analytics",
            ),
        )

    # Update brand fields
    updated = audit_service.update_brand(
        db_session,
        brand.id,
        BrandUpdate(geography="EMEA", aliases=["Acme", "Acme Cloud"]),
    )
    assert updated.geography == "EMEA"
    assert updated.aliases_json == ["Acme", "Acme Cloud"]

    # Archive brand safely
    archived = audit_service.archive_brand(db_session, brand.id)
    assert archived.is_archived is True
    assert audit_service.list_brands(db_session, audit.id) == []
    assert len(audit_service.list_brands(db_session, audit.id, include_archived=True)) == 1


def test_competitor_two_to_five_rules_duplicates_and_safe_removal(db_session: Session) -> None:
    audit = audit_service.create_audit(db_session, AuditCreate(name="Competitor Rules Audit"))
    audit_service.create_brand(
        db_session,
        audit.id,
        BrandCreate(
            name="Acme Analytics",
            website_url="https://acmeanalytics.example.com",
            industry="SaaS",
            category="Analytics",
        ),
    )

    # Cannot add target brand as a competitor
    with pytest.raises(DuplicateError):
        audit_service.create_competitor(
            db_session, audit.id, CompetitorCreate(name="acme analytics")
        )

    # 1 competitor is below minimum readiness (2)
    c1 = audit_service.create_competitor(
        db_session,
        audit.id,
        CompetitorCreate(
            name="MetricPulse",
            website_url="https://metricpulse.example.com",
            aliases=["Metric Pulse"],
            category="Analytics",
            description="Competitor 1",
        ),
    )
    readiness_1 = audit_service.check_competitor_readiness(db_session, audit.id)
    assert readiness_1.is_ready is False
    assert readiness_1.active_count == 1

    # Duplicate competitor rejected
    with pytest.raises(DuplicateError):
        audit_service.create_competitor(
            db_session, audit.id, CompetitorCreate(name="METRICPULSE")
        )

    # Add 4 more (total 5)
    for idx in range(2, 6):
        audit_service.create_competitor(
            db_session,
            audit.id,
            CompetitorCreate(name=f"Competitor {idx}", website_url=f"https://comp{idx}.example.com"),
        )

    readiness_5 = audit_service.check_competitor_readiness(db_session, audit.id)
    assert readiness_5.is_ready is True
    assert readiness_5.active_count == 5

    # 6th active competitor must be rejected
    with pytest.raises(BusinessRuleError):
        audit_service.create_competitor(
            db_session, audit.id, CompetitorCreate(name="Competitor 6")
        )

    # Update competitor
    updated_c1 = audit_service.update_competitor(
        db_session, c1.id, CompetitorUpdate(category="Enterprise BI")
    )
    assert updated_c1.category == "Enterprise BI"

    # Removing unreferenced competitor deletes it
    c5 = audit_service.list_competitors(db_session, audit.id)[-1]
    assert audit_service.remove_competitor(db_session, c5.id) == "deleted"
    assert len(audit_service.list_competitors(db_session, audit.id)) == 4

    # Removing referenced competitor archives it instead of deleting
    platform = AIPlatform(name="ChatGPT", slug="chatgpt", provider="OpenAI")
    db_session.add(platform)
    db_session.flush()
    q = SearchQuery(
        audit_id=audit.id,
        query_text="Best analytics tools",
        normalized_query="best analytics tools",
        intent_category="recommendation",
    )
    db_session.add(q)
    db_session.flush()
    resp = AIResponse(
        audit_id=audit.id,
        query_id=q.id,
        platform_id=platform.id,
        response_text="MetricPulse is a top option.",
        response_hash=compute_response_hash("MetricPulse is a top option."),
        provenance="manual",
    )
    db_session.add(resp)
    db_session.flush()
    db_session.add(
        BrandMention(
            response_id=resp.id,
            competitor_id=c1.id,
            entity_type="competitor",
            matched_text="MetricPulse",
            mention_type="explicit_recommendation",
        )
    )
    db_session.flush()

    assert audit_service.remove_competitor(db_session, c1.id) == "archived"
    assert audit_service.get_competitor(db_session, c1.id).is_archived is True
