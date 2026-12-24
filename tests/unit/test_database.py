"""Unit tests for BrandSight AI database schema, constraints, init, and demo seeding."""

from pathlib import Path

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.init_db import DEMO_AUDIT_NAME, init_db, seed_default_platforms, seed_demo_data
from app.db.session import create_db_engine, session_scope
from app.models import (
    AIPlatform,
    AIResponse,
    Audit,
    Brand,
    BrandMention,
    Citation,
    Competitor,
    Recommendation,
    SearchQuery,
    VisibilityMetric,
    compute_response_hash,
)

EXPECTED_TABLES = {
    "audits",
    "brands",
    "competitors",
    "search_queries",
    "ai_platforms",
    "ai_responses",
    "brand_mentions",
    "citations",
    "visibility_metrics",
    "recommendations",
}


def test_all_ten_tables_are_created(db_engine) -> None:
    inspector = inspect(db_engine)
    actual_tables = set(inspector.get_table_names())
    assert EXPECTED_TABLES.issubset(actual_tables)


def test_sqlite_foreign_keys_pragma_is_enabled(db_session: Session) -> None:
    pragma_value = db_session.execute(text("PRAGMA foreign_keys")).scalar_one()
    assert pragma_value == 1


def test_full_crud_and_relationships(db_session: Session) -> None:
    audit = Audit(name="Q1 Visibility Audit", description="Real audit", status="active")
    platform = AIPlatform(name="ChatGPT", slug="chatgpt", provider="OpenAI", default_model="gpt-4o")
    db_session.add_all([audit, platform])
    db_session.flush()

    brand = Brand(
        audit_id=audit.id,
        name="Northstar Cloud",
        canonical_name="northstar cloud",
        aliases_json=["Northstar", "NS Cloud"],
        website_url="https://northstar.example.com",
        domain="northstar.example.com",
    )
    competitor = Competitor(
        audit_id=audit.id,
        name="Orbit Data",
        canonical_name="orbit data",
        aliases_json=["Orbit"],
        website_url="https://orbit.example.com",
        domain="orbit.example.com",
    )
    query = SearchQuery(
        audit_id=audit.id,
        query_text="Best cloud analytics platform for startups",
        normalized_query="best cloud analytics platform for startups",
        intent_category="recommendation",
        priority=1,
    )
    db_session.add_all([brand, competitor, query])
    db_session.flush()

    body = "Northstar Cloud is recommended alongside Orbit Data. Source: https://northstar.example.com/docs"
    response = AIResponse(
        audit_id=audit.id,
        query_id=query.id,
        platform_id=platform.id,
        model_name="gpt-4o",
        response_text=body,
        response_hash=compute_response_hash(body),
        provenance="manual",
        collection_method="manual_entry",
    )
    db_session.add(response)
    db_session.flush()

    mention = BrandMention(
        response_id=response.id,
        brand_id=brand.id,
        entity_type="brand",
        matched_text="Northstar Cloud",
        mention_type="explicit_recommendation",
        sentiment="positive",
        position_index=0,
        confidence=0.98,
    )
    citation = Citation(
        response_id=response.id,
        raw_url="https://northstar.example.com/docs",
        normalized_url="https://northstar.example.com/docs",
        domain="northstar.example.com",
        position_index=0,
    )
    metric = VisibilityMetric(
        audit_id=audit.id,
        brand_id=brand.id,
        platform_id=platform.id,
        intent_category="recommendation",
        metric_name="brand_recommendation_rate",
        metric_value=100.0,
        numerator=1.0,
        denominator=1.0,
        unit="percentage",
        sample_size=1,
        provenance_scope="manual",
    )
    rec = Recommendation(
        audit_id=audit.id,
        brand_id=brand.id,
        title="Expand comparison guides",
        issue_summary="Limited comparison coverage.",
        recommended_action="Publish structured head-to-head comparison pages.",
        business_relevance="Supports commercial evaluation queries.",
        target_metric="brand_mention_rate",
        priority="medium",
        evidence_strength="limited",
        evidence_json={"response_ids": [response.id]},
        status="open",
    )
    db_session.add_all([mention, citation, metric, rec])
    db_session.commit()

    # Verify timestamps and relationships
    loaded_audit = db_session.get(Audit, audit.id)
    assert loaded_audit is not None
    assert loaded_audit.created_at is not None
    assert loaded_audit.updated_at is not None
    assert len(loaded_audit.brands) == 1
    assert len(loaded_audit.competitors) == 1
    assert len(loaded_audit.search_queries) == 1
    assert len(loaded_audit.ai_responses) == 1
    assert len(loaded_audit.ai_responses[0].brand_mentions) == 1
    assert len(loaded_audit.ai_responses[0].citations) == 1
    assert len(loaded_audit.visibility_metrics) == 1
    assert len(loaded_audit.recommendations) == 1

    # Verify update
    loaded_audit.status = "completed"
    db_session.commit()
    assert db_session.get(Audit, audit.id).status == "completed"

    # Verify cascade delete removes child rows cleanly
    db_session.delete(loaded_audit)
    db_session.commit()
    assert db_session.scalars(select(Brand)).all() == []
    assert db_session.scalars(select(AIResponse)).all() == []
    assert db_session.scalars(select(BrandMention)).all() == []
    assert db_session.scalars(select(Citation)).all() == []
    assert db_session.scalars(select(VisibilityMetric)).all() == []
    assert db_session.scalars(select(Recommendation)).all() == []
    # Reference platform remains intact
    assert len(db_session.scalars(select(AIPlatform)).all()) == 1


def test_provenance_check_constraint_rejects_invalid_value(db_session: Session) -> None:
    audit = Audit(name="Provenance Check Audit")
    platform = AIPlatform(name="Claude", slug="claude", provider="Anthropic")
    db_session.add_all([audit, platform])
    db_session.flush()

    query = SearchQuery(
        audit_id=audit.id,
        query_text="Best CRM tools",
        normalized_query="best crm tools",
        intent_category="commercial_investigation",
    )
    db_session.add(query)
    db_session.flush()

    bad_response = AIResponse(
        audit_id=audit.id,
        query_id=query.id,
        platform_id=platform.id,
        response_text="Sample text",
        response_hash=compute_response_hash("Sample text"),
        provenance="scraped_unknown",
    )
    db_session.add(bad_response)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_intent_category_and_mention_xor_constraints(db_session: Session) -> None:
    audit = Audit(name="Constraint Audit")
    platform = AIPlatform(name="Gemini", slug="gemini", provider="Google")
    db_session.add_all([audit, platform])
    db_session.flush()

    bad_query = SearchQuery(
        audit_id=audit.id,
        query_text="Invalid intent test",
        normalized_query="invalid intent test",
        intent_category="invalid_intent",
    )
    db_session.add(bad_query)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # Re-create valid parent objects for mention XOR check
    audit = Audit(name="Mention XOR Audit")
    platform = AIPlatform(name="Perplexity", slug="perplexity", provider="Perplexity AI")
    db_session.add_all([audit, platform])
    db_session.flush()

    brand = Brand(audit_id=audit.id, name="Alpha", canonical_name="alpha")
    comp = Competitor(audit_id=audit.id, name="Beta", canonical_name="beta")
    query = SearchQuery(
        audit_id=audit.id,
        query_text="Alpha vs Beta",
        normalized_query="alpha vs beta",
        intent_category="comparison",
    )
    db_session.add_all([brand, comp, query])
    db_session.flush()

    resp = AIResponse(
        audit_id=audit.id,
        query_id=query.id,
        platform_id=platform.id,
        response_text="Alpha vs Beta",
        response_hash=compute_response_hash("Alpha vs Beta"),
        provenance="api",
    )
    db_session.add(resp)
    db_session.flush()

    # Setting both brand_id and competitor_id must fail XOR constraint
    invalid_mention = BrandMention(
        response_id=resp.id,
        brand_id=brand.id,
        competitor_id=comp.id,
        entity_type="brand",
        matched_text="Alpha",
        mention_type="mention",
    )
    db_session.add(invalid_mention)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_uniqueness_and_duplicate_handling(db_session: Session) -> None:
    audit = Audit(name="Duplicate Handling Audit")
    platform = AIPlatform(name="ChatGPT", slug="chatgpt", provider="OpenAI")
    db_session.add_all([audit, platform])
    db_session.flush()

    # Duplicate brand canonical_name within same audit
    db_session.add(Brand(audit_id=audit.id, name="Acme", canonical_name="acme"))
    db_session.flush()
    db_session.add(Brand(audit_id=audit.id, name="ACME", canonical_name="acme"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # Duplicate AIResponse (same audit, query, platform, response_hash)
    audit = Audit(name="Response Dedup Audit")
    platform = AIPlatform(name="ChatGPT", slug="chatgpt", provider="OpenAI")
    db_session.add_all([audit, platform])
    db_session.flush()

    query = SearchQuery(
        audit_id=audit.id,
        query_text="Top SEO tools",
        normalized_query="top seo tools",
        intent_category="informational",
    )
    db_session.add(query)
    db_session.flush()

    text_body = "Tool A and Tool B are popular."
    r1 = AIResponse(
        audit_id=audit.id,
        query_id=query.id,
        platform_id=platform.id,
        response_text=text_body,
        response_hash=compute_response_hash(text_body),
        provenance="manual",
    )
    db_session.add(r1)
    db_session.flush()

    r2_dup = AIResponse(
        audit_id=audit.id,
        query_id=query.id,
        platform_id=platform.id,
        response_text=text_body,
        response_hash=compute_response_hash(text_body),
        provenance="manual",
    )
    db_session.add(r2_dup)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_init_db_is_idempotent_and_creates_parent_directory(tmp_path: Path) -> None:
    nested_db = tmp_path / "nested" / "dir" / "brandsight.db"
    engine = create_db_engine(f"sqlite:///{nested_db.as_posix()}")
    try:
        init_db(engine=engine, seed_platforms=True)
        init_db(engine=engine, seed_platforms=True)
        assert nested_db.exists()
        with session_scope(engine) as session:
            platforms = session.scalars(select(AIPlatform)).all()
            assert len(platforms) == 5
            assert seed_default_platforms(session) == 0
    finally:
        engine.dispose()


def test_demo_seeding_is_repeatable_queryable_and_preserves_user_data(db_engine) -> None:
    # Create a real user audit first
    with session_scope(db_engine) as session:
        user_audit = Audit(name="Client Live Audit", status="active", is_demo=False)
        session.add(user_audit)
        session.flush()
        user_audit_id = user_audit.id

    # First seed creates demo audit
    with session_scope(db_engine) as session:
        first = seed_demo_data(session, reset_demo=False)
        assert first.created is True
        assert first.skipped is False

    # Second seed skips without duplicating or failing
    with session_scope(db_engine) as session:
        second = seed_demo_data(session, reset_demo=False)
        assert second.created is False
        assert second.skipped is True
        assert second.audit_id == first.audit_id

    # Verify synthetic_demo records are explicitly identifiable and queryable
    with session_scope(db_engine) as session:
        demo_audits = session.scalars(select(Audit).where(Audit.is_demo.is_(True))).all()
        assert len(demo_audits) == 1
        assert demo_audits[0].name == DEMO_AUDIT_NAME

        synthetic_responses = session.scalars(
            select(AIResponse).where(AIResponse.provenance == "synthetic_demo")
        ).all()
        assert len(synthetic_responses) == 2

        # Resetting demo audit still preserves user data untouched
        reset_result = seed_demo_data(session, reset_demo=True)
        assert reset_result.created is True
        assert session.get(Audit, user_audit_id) is not None
        assert session.get(Audit, user_audit_id).name == "Client Live Audit"
