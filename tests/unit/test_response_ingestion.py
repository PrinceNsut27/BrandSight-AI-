"""Unit tests for manual AI response entry, CSV import, provenance, and provider adapter."""

import pytest
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.orm import Session

from app.db.init_db import seed_default_platforms
from app.schemas import AIResponseCreate, AuditCreate, SearchQueryCreate
from app.services import audit_service, query_service, response_service
from app.services.exceptions import BusinessRuleError, DuplicateError, ValidationError
from app.services.provider_adapter import DisabledProviderAdapter


def _setup_audit_query_platform(db_session: Session):
    seed_default_platforms(db_session)
    audit = audit_service.create_audit(db_session, AuditCreate(name="Response Ingestion Audit"))
    query = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(
            query_text="Best B2B analytics platform for SaaS",
            intent_category="recommendation",
        ),
    )
    platforms = response_service.list_platforms(db_session)
    chatgpt = next(p for p in platforms if p.slug == "chatgpt")
    return audit, query, chatgpt


def test_manual_response_entry_preserves_original_text_and_detects_duplicates(
    db_session: Session,
) -> None:
    audit, query, chatgpt = _setup_audit_query_platform(db_session)

    original_text = "  Line 1: Acme Analytics is listed.\n\n  Line 2: MetricPulse is also mentioned.  "
    created = response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=query.id,
            platform_id=chatgpt.id,
            model_name="gpt-4o",
            response_text=original_text,
            geography="United States",
            provenance="manual",
            collection_method="manual_entry",
            source_metadata={"session": "analyst-1"},
            notes="Captured manually",
        ),
    )

    assert created.response_text == original_text
    assert created.provenance == "manual"
    assert created.geography == "United States"
    assert created.source_metadata_json == {"session": "analyst-1"}

    # Exact or whitespace-equivalent duplicate is rejected
    with pytest.raises(DuplicateError):
        response_service.create_response(
            db_session,
            audit.id,
            AIResponseCreate(
                query_id=query.id,
                platform_id=chatgpt.id,
                response_text="Line 1: Acme Analytics is listed. Line 2: MetricPulse is also mentioned.",
                provenance="manual",
            ),
        )

    # Blank response text or invalid provenance fails Pydantic validation
    with pytest.raises(PydanticValidationError):
        AIResponseCreate(query_id=query.id, platform_id=chatgpt.id, response_text="   ")

    with pytest.raises(PydanticValidationError):
        AIResponseCreate(
            query_id=query.id,
            platform_id=chatgpt.id,
            response_text="Valid text",
            provenance="scraped",  # type: ignore[arg-type]
        )


def test_csv_template_valid_import_malformed_rows_and_duplicates(db_session: Session) -> None:
    audit, query, _chatgpt = _setup_audit_query_platform(db_session)

    template = response_service.get_response_csv_template()
    assert "query_text,platform,model_name,response_text,collected_at,geography,provenance" in template

    # Empty file raises ValidationError
    with pytest.raises(ValidationError):
        response_service.import_responses_csv(db_session, audit.id, "   ")

    # Missing required columns raises ValidationError
    with pytest.raises(ValidationError):
        response_service.import_responses_csv(
            db_session, audit.id, "query_text,response_text\nHello,World"
        )

    csv_data = "\n".join(
        [
            "query_text,platform,model_name,response_text,collected_at,geography,provenance,collection_method,notes",
            f'"{query.query_text}",ChatGPT,gpt-4o,"Acme Analytics is a top pick for SaaS teams.",2026-03-01T10:00:00Z,US,manual,csv_import,ok row',
            f'"{query.query_text}",ChatGPT,gpt-4o,"Acme Analytics is a top pick for SaaS teams.",2026-03-01T10:05:00Z,US,manual,csv_import,duplicate row',
            f'"{query.query_text}",Perplexity,sonar,"Synthetic demo answer mentioning MetricPulse.",2026-03-02T12:00:00Z,UK,synthetic_demo,csv_import,demo row',
            '"Unknown query not in audit",ChatGPT,gpt-4o,"Some answer",2026-03-01T10:00:00Z,US,manual,csv_import,bad query',
            f'"{query.query_text}",UnknownBot,v1,"Some answer",2026-03-01T10:00:00Z,US,manual,csv_import,bad platform',
            f'"{query.query_text}",Claude,claude-3-5,"Some answer",not-a-date,US,manual,csv_import,bad date',
            f'"{query.query_text}",Claude,claude-3-5,"Some answer",2026-03-01T10:00:00Z,US,fabricated,csv_import,bad provenance',
            f'"{query.query_text}",Claude,claude-3-5,"   ",2026-03-01T10:00:00Z,US,manual,csv_import,blank text',
        ]
    )

    result = response_service.import_responses_csv(
        db_session, audit.id, csv_data, source_file="march_audit.csv"
    )
    assert result.total_rows == 8
    assert result.accepted_rows == 2
    assert result.duplicate_rows == 1
    assert result.rejected_rows == 5
    assert len(result.errors) == 6  # 1 duplicate notice + 5 rejected errors

    # Provenance separation works cleanly
    manual_rows = response_service.list_responses(db_session, audit.id, provenance="manual")
    demo_rows = response_service.list_responses(db_session, audit.id, provenance="synthetic_demo")
    assert len(manual_rows) == 1
    assert manual_rows[0].source_file == "march_audit.csv"
    assert len(demo_rows) == 1
    assert demo_rows[0].provenance == "synthetic_demo"


def test_disabled_provider_adapter_requires_no_paid_api() -> None:
    adapter = DisabledProviderAdapter("openai")
    assert adapter.is_enabled is False
    with pytest.raises(BusinessRuleError):
        adapter.fetch_response("Best analytics tools")
