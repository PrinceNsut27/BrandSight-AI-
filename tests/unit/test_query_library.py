"""Unit tests for the Customer-Intent Search Query Library, CSV import/export, and demo queries."""

import pytest
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.orm import Session

from app.models import AIPlatform, AIResponse, compute_response_hash
from app.models.enums import INTENT_CATEGORIES
from app.schemas import AuditCreate, BrandCreate, SearchQueryCreate, SearchQueryUpdate
from app.services import audit_service, query_service
from app.services.exceptions import DuplicateError, NotFoundError, ValidationError


def test_all_six_intent_categories_crud_search_and_filter(db_session: Session) -> None:
    audit = audit_service.create_audit(db_session, AuditCreate(name="Query Library Audit"))
    brand = audit_service.create_brand(
        db_session,
        audit.id,
        BrandCreate(
            name="Acme Analytics",
            website_url="https://acmeanalytics.example.com",
            industry="B2B SaaS",
            category="Analytics",
        ),
    )

    created_ids: list[int] = []
    for idx, intent in enumerate(INTENT_CATEGORIES, start=1):
        q = query_service.create_query(
            db_session,
            audit.id,
            SearchQueryCreate(
                query_text=f"Sample {intent} query number {idx}",
                intent_category=intent,  # type: ignore[arg-type]
                brand_id=brand.id,
                category="Core Funnel",
                persona="Marketing Lead",
                priority=min(idx, 5),
            ),
        )
        created_ids.append(q.id)

    assert len(query_service.list_queries(db_session, audit.id)) == 6

    # Filter by each exact intent category
    for intent in INTENT_CATEGORIES:
        filtered = query_service.list_queries(db_session, audit.id, intent_category=intent)
        assert len(filtered) == 1
        assert filtered[0].intent_category == intent

    # Invalid intent filter rejected
    with pytest.raises(ValidationError):
        query_service.list_queries(db_session, audit.id, intent_category="unknown_intent")

    # Invalid intent on create rejected
    with pytest.raises(PydanticValidationError):
        SearchQueryCreate(query_text="Bad intent query", intent_category="navigational")  # type: ignore[arg-type]

    # Search by substring
    search_hits = query_service.list_queries(db_session, audit.id, search="local_discovery")
    assert len(search_hits) == 1
    assert search_hits[0].intent_category == "local_discovery"

    # Duplicate query prevented (case-insensitive)
    with pytest.raises(DuplicateError):
        query_service.create_query(
            db_session,
            audit.id,
            SearchQueryCreate(
                query_text="  SAMPLE informational QUERY number 1 ",
                intent_category="informational",
            ),
        )

    # Update query
    updated = query_service.update_query(
        db_session,
        created_ids[0],
        SearchQueryUpdate(priority=5, category="Updated Category"),
    )
    assert updated.priority == 5
    assert updated.category == "Updated Category"

    # Missing query raises NotFoundError
    with pytest.raises(NotFoundError):
        query_service.get_query(db_session, 999999)


def test_query_safe_delete_or_archive(db_session: Session) -> None:
    audit = audit_service.create_audit(db_session, AuditCreate(name="Query Archive Audit"))
    q_unused = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(query_text="Unused query", intent_category="informational"),
    )
    q_used = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(query_text="Used query", intent_category="recommendation"),
    )

    platform = AIPlatform(name="Perplexity", slug="perplexity", provider="Perplexity AI")
    db_session.add(platform)
    db_session.flush()
    db_session.add(
        AIResponse(
            audit_id=audit.id,
            query_id=q_used.id,
            platform_id=platform.id,
            response_text="Collected answer text",
            response_hash=compute_response_hash("Collected answer text"),
            provenance="manual",
        )
    )
    db_session.flush()

    assert query_service.delete_or_archive_query(db_session, q_unused.id) == "deleted"
    assert query_service.delete_or_archive_query(db_session, q_used.id) == "archived"
    assert query_service.get_query(db_session, q_used.id).is_archived is True
    assert query_service.list_queries(db_session, audit.id) == []
    assert len(query_service.list_queries(db_session, audit.id, include_archived=True)) == 1


def test_csv_import_validation_errors_and_export_roundtrip(db_session: Session) -> None:
    audit = audit_service.create_audit(db_session, AuditCreate(name="CSV Audit"))

    # Missing required column raises ValidationError
    with pytest.raises(ValidationError):
        query_service.import_queries_csv(db_session, audit.id, "query_text,persona\nHello world,PM")

    csv_payload = "\n".join(
        [
            "query_text,intent_category,category,persona,region,priority,is_demo",
            "Best B2B CRM for startups,recommendation,CRM,Founder,US,1,false",
            "Best B2B CRM for startups,recommendation,CRM,Founder,US,1,false",  # duplicate
            "Compare HubSpot vs Pipedrive,comparison,CRM,Sales VP,US,2,false",
            "Bad intent row,invalid_intent,CRM,PM,US,1,false",  # invalid intent
            "Bad priority row,informational,CRM,PM,US,notanint,false",  # invalid priority
            "Hi,informational,CRM,PM,US,1,false",  # too short (<3 chars)
            "Bad bool row,transactional,CRM,PM,US,1,maybe",  # invalid boolean
        ]
    )

    result = query_service.import_queries_csv(db_session, audit.id, csv_payload)
    assert result.total_rows == 7
    assert result.imported_count == 2
    assert result.skipped_duplicates == 1
    assert result.error_count == 4

    error_fields_by_row = {err.row_number: err.field for err in result.errors}
    assert error_fields_by_row == {
        5: "intent_category",
        6: "priority",
        7: "query_text",
        8: "is_demo",
    }

    # Export CSV and verify round-trip content
    exported = query_service.export_queries_csv(db_session, audit.id)
    assert "Best B2B CRM for startups" in exported
    assert "Compare HubSpot vs Pipedrive" in exported
    assert "query_text,intent_category,category,persona,region,priority,is_demo" in exported


def test_demo_queries_generation_labelling_and_idempotency(db_session: Session) -> None:
    audit = audit_service.create_audit(db_session, AuditCreate(name="Demo Queries Audit"))

    # Add a real user query first
    user_query = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(
            query_text="Real client search query about cybersecurity",
            intent_category="informational",
            is_demo=False,
        ),
    )

    # Seed configurable industry demo queries
    first_seed = query_service.seed_demo_queries(
        db_session,
        audit.id,
        industry="Cloud Cybersecurity",
        brand_name="ShieldVault",
        competitor_name="CyberGuard",
        region="United Kingdom",
    )
    assert first_seed.created_count == 36
    assert first_seed.created_count >= 30
    assert first_seed.skipped_existing == 0
    assert first_seed.total_demo_queries == 36

    # Repeat seed is idempotent
    second_seed = query_service.seed_demo_queries(
        db_session,
        audit.id,
        industry="Cloud Cybersecurity",
        brand_name="ShieldVault",
        competitor_name="CyberGuard",
        region="United Kingdom",
    )
    assert second_seed.created_count == 0
    assert second_seed.skipped_existing == 36

    # Verify demo queries are clearly distinguishable from user queries
    demo_only = query_service.list_queries(db_session, audit.id, is_demo=True)
    user_only = query_service.list_queries(db_session, audit.id, is_demo=False)
    assert len(demo_only) == 36
    assert len(user_only) == 1
    assert user_only[0].id == user_query.id
    assert all(q.is_demo is True and (q.category or "").startswith("[DEMO]") for q in demo_only)

    # Verify all 6 intent categories have 6 demo queries each
    for intent in INTENT_CATEGORIES:
        count_for_intent = len(
            query_service.list_queries(db_session, audit.id, intent_category=intent, is_demo=True)
        )
        assert count_for_intent == 6
