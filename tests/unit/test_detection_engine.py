"""Unit tests for Brand & Competitor detection, classification, and human review."""

from sqlalchemy.orm import Session

from app.db.init_db import seed_default_platforms
from app.schemas import (
    AIResponseCreate,
    AuditCreate,
    BrandCreate,
    BrandMentionReview,
    CompetitorCreate,
    SearchQueryCreate,
)
from app.services import audit_service, detection_service, query_service, response_service


def _setup_detection_fixture(db_session: Session):
    seed_default_platforms(db_session)
    audit = audit_service.create_audit(db_session, AuditCreate(name="Detection Engine Audit"))
    brand = audit_service.create_brand(
        db_session,
        audit.id,
        BrandCreate(
            name="Acme Analytics",
            website_url="https://acmeanalytics.example.com",
            aliases=["Acme", "Acme BI"],
            industry="B2B SaaS",
            category="Analytics",
        ),
    )
    comp1 = audit_service.create_competitor(
        db_session,
        audit.id,
        CompetitorCreate(
            name="MetricPulse",
            website_url="https://metricpulse.example.com",
            aliases=["Pulse"],  # intentionally ambiguous short/common alias
        ),
    )
    comp2 = audit_service.create_competitor(
        db_session,
        audit.id,
        CompetitorCreate(
            name="InsightGrid",
            website_url="https://insightgrid.example.com",
            aliases=["IG"],  # intentionally short ambiguous alias (<=3 chars)
        ),
    )
    query = query_service.create_query(
        db_session,
        audit.id,
        SearchQueryCreate(
            query_text="Compare B2B analytics platforms",
            intent_category="comparison",
        ),
    )
    chatgpt = next(p for p in response_service.list_platforms(db_session) if p.slug == "chatgpt")
    return audit, brand, comp1, comp2, query, chatgpt


def test_plain_mention_vs_explicit_recommendation_and_punctuation(db_session: Session) -> None:
    audit, brand, _c1, _c2, query, chatgpt = _setup_detection_fixture(db_session)

    # Plain mention: must NOT be inferred as explicit_recommendation
    r_plain = response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=query.id,
            platform_id=chatgpt.id,
            response_text="Several vendors operate in this space, including (ACME BI) and others.",
            provenance="manual",
        ),
    )
    plain_mentions = detection_service.detect_mentions_for_response(db_session, r_plain.id)
    assert len(plain_mentions) == 1
    assert plain_mentions[0].brand_id == brand.id
    assert plain_mentions[0].matched_alias == "Acme BI"
    assert plain_mentions[0].mention_type == "mention"
    assert plain_mentions[0].detection_method == "rule_based"

    # Explicit recommendation with possessive punctuation
    r_rec = response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=query.id,
            platform_id=chatgpt.id,
            response_text="We strongly recommend Acme Analytics's self-serve suite as the top choice for SaaS teams.",
            provenance="manual",
        ),
    )
    rec_mentions = detection_service.detect_mentions_for_response(db_session, r_rec.id)
    assert len(rec_mentions) == 1
    assert rec_mentions[0].mention_type == "explicit_recommendation"
    assert rec_mentions[0].sentiment == "positive"
    assert rec_mentions[0].needs_review is False


def test_false_positive_substring_avoidance(db_session: Session) -> None:
    audit, _brand, _c1, _c2, query, chatgpt = _setup_detection_fixture(db_session)

    r_fp = response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=query.id,
            platform_id=chatgpt.id,
            response_text="Acmena Corp, Macme Labs, MetricPulses, and BigIGroup are unrelated names.",
            provenance="manual",
        ),
    )
    mentions = detection_service.detect_mentions_for_response(db_session, r_fp.id)
    assert mentions == []


def test_negation_comparison_and_multiple_brands_in_one_response(db_session: Session) -> None:
    audit, brand, comp1, comp2, query, chatgpt = _setup_detection_fixture(db_session)

    text = (
        "I would not recommend Acme Analytics for small teams because it is overpriced. "
        "MetricPulse vs InsightGrid is a closer head-to-head comparison for mid-market teams."
    )
    resp = response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=query.id,
            platform_id=chatgpt.id,
            response_text=text,
            provenance="manual",
        ),
    )
    mentions = detection_service.detect_mentions_for_response(db_session, resp.id)
    assert len(mentions) == 3

    by_entity = {
        (m.entity_type, m.brand_id or m.competitor_id): m for m in mentions
    }
    assert by_entity[("brand", brand.id)].mention_type == "negative_or_cautionary"
    assert by_entity[("brand", brand.id)].sentiment == "negative"
    assert by_entity[("competitor", comp1.id)].mention_type == "comparison"
    assert by_entity[("competitor", comp2.id)].mention_type == "comparison"


def test_ambiguous_aliases_flag_human_review_and_preserve_reviews_on_rerun(
    db_session: Session,
) -> None:
    audit, _brand, comp1, comp2, query, chatgpt = _setup_detection_fixture(db_session)

    resp = response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=query.id,
            platform_id=chatgpt.id,
            response_text="Teams often check Pulse for quick updates, while IG is mentioned in forums.",
            provenance="manual",
        ),
    )
    summary = detection_service.detect_mentions_for_audit(db_session, audit.id)
    assert summary.responses_processed == 1
    assert summary.mentions_created == 2
    assert summary.mentions_flagged_for_review == 2

    review_queue = detection_service.list_mentions_needing_review(db_session, audit.id)
    assert len(review_queue) == 2

    # Human reviewer confirms comp1's mention
    pulse_mention = next(m for m in review_queue if m.competitor_id == comp1.id)
    reviewed = detection_service.review_mention(
        db_session,
        pulse_mention.id,
        BrandMentionReview(
            mention_type="mention",
            sentiment="neutral",
            review_notes="Confirmed reference to MetricPulse.",
        ),
    )
    assert reviewed.reviewed_by_human is True
    assert reviewed.needs_review is False
    assert reviewed.detection_method == "human_reviewed"

    # Re-running audit detection preserves the human-reviewed record without duplicating it
    rerun = detection_service.detect_mentions_for_audit(db_session, audit.id)
    assert rerun.human_reviewed_preserved == 1
    assert len(detection_service.list_mentions_needing_review(db_session, audit.id)) == 1
    all_mentions = detection_service.list_mentions_for_response(db_session, resp.id)
    assert len(all_mentions) == 2
    assert any(m.competitor_id == comp2.id and m.needs_review is True for m in all_mentions)


def test_entity_scoped_classification_audit_cases(db_session: Session) -> None:
    """Verify each entity is classified by its own clause/relation rather than whole-sentence bleed."""
    audit, brand, comp1, comp2, query, chatgpt = _setup_detection_fixture(db_session)

    cases = [
        (
            "We recommend Acme Analytics over MetricPulse.",
            {("brand", brand.id): "explicit_recommendation", ("competitor", comp1.id): "comparison"},
        ),
        (
            "Acme Analytics is recommended, while MetricPulse is not recommended.",
            {("brand", brand.id): "explicit_recommendation", ("competitor", comp1.id): "negative_or_cautionary"},
        ),
        (
            "Acme Analytics is better than MetricPulse.",
            {("brand", brand.id): "comparison", ("competitor", comp1.id): "comparison"},
        ),
        (
            "Acme Analytics is mentioned but not recommended.",
            {("brand", brand.id): "negative_or_cautionary"},
        ),
        (
            "We do not recommend Acme Analytics.",
            {("brand", brand.id): "negative_or_cautionary"},
        ),
    ]

    for text, expected in cases:
        resp = response_service.create_response(
            db_session,
            audit.id,
            AIResponseCreate(
                query_id=query.id,
                platform_id=chatgpt.id,
                response_text=text,
                provenance="manual",
            ),
        )
        mentions = detection_service.detect_mentions_for_response(db_session, resp.id)
        actual = {(m.entity_type, m.brand_id or m.competitor_id): m.mention_type for m in mentions}
        assert actual == expected, f"Mismatch for sentence: {text!r}"

    # Multi-brand paragraph: each brand gets its own independent classification
    paragraph = (
        "Acme Analytics is a leading choice for mid-market teams. "
        "MetricPulse is mentioned in older buyer guides. "
        "However, we do not recommend InsightGrid due to poor support."
    )
    r_para = response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=query.id,
            platform_id=chatgpt.id,
            response_text=paragraph,
            provenance="manual",
        ),
    )
    para_mentions = detection_service.detect_mentions_for_response(db_session, r_para.id)
    para_map = {(m.entity_type, m.brand_id or m.competitor_id): m.mention_type for m in para_mentions}
    assert para_map == {
        ("brand", brand.id): "explicit_recommendation",
        ("competitor", comp1.id): "mention",
        ("competitor", comp2.id): "negative_or_cautionary",
    }

    # Contradictory recommendation + caution in the same clause flags human review
    r_contra = response_service.create_response(
        db_session,
        audit.id,
        AIResponseCreate(
            query_id=query.id,
            platform_id=chatgpt.id,
            response_text="Acme Analytics is our top pick and recommended, but it is overpriced.",
            provenance="manual",
        ),
    )
    contra_mentions = detection_service.detect_mentions_for_response(db_session, r_contra.id)
    assert len(contra_mentions) == 1
    assert contra_mentions[0].mention_type == "negative_or_cautionary"
    assert contra_mentions[0].needs_review is True
    assert contra_mentions[0].sentiment == "mixed"
