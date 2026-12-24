"""Evidence-linked GEO/AEO Recommendation Engine.

Generates practical, reviewable recommendations strictly from existing
metrics, competitor intelligence, citation intelligence, and brand profile records.
Never promises guaranteed AI rankings, mentions, or citations.
"""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AIResponse, Brand, BrandMention, Citation, Recommendation, SearchQuery
from app.models.enums import PRIORITY_VALUES, RECOMMENDATION_STATUSES
from app.schemas.analytics import AnalyticsFilter
from app.schemas.recommendation import RecommendationCreate, RecommendationUpdate
from app.services import citation_service, competitor_service, metrics_service
from app.services.analytics_helpers import load_filtered_responses
from app.services.audit_service import get_audit
from app.services.exceptions import NotFoundError, ValidationError

RECOMMENDATION_CSV_COLUMNS = [
    "id",
    "title",
    "priority",
    "status",
    "evidence_strength",
    "target_metric",
    "issue_summary",
    "recommended_action",
    "business_relevance",
    "evidence_json",
    "review_notes",
]


def _compute_evidence_strength(sample_size: int, provenance_scope: str) -> str:
    """Calibrate evidence strength honestly by sample size and provenance."""
    if provenance_scope == "synthetic_demo" or sample_size < 3:
        return "preliminary"
    if sample_size >= 20:
        return "strong"
    if sample_size >= 10:
        return "moderate"
    return "limited"


def validate_evidence_references(
    session: Session, audit_id: int, evidence_json: dict[str, Any]
) -> None:
    """Verify that every referenced entity ID in ``evidence_json`` exists and belongs to ``audit_id``."""
    if not isinstance(evidence_json, dict):
        raise ValidationError("evidence_json must be a JSON object.")

    brand_id = evidence_json.get("brand_id")
    if brand_id is not None:
        brand = session.get(Brand, brand_id)
        if brand is None or brand.audit_id != audit_id:
            raise ValidationError(
                f"Evidence reference brand_id={brand_id} does not exist in audit id={audit_id}."
            )

    query_ids = evidence_json.get("query_ids") or []
    if query_ids:
        found_qids = set(
            session.scalars(
                select(SearchQuery.id).where(
                    SearchQuery.audit_id == audit_id, SearchQuery.id.in_(query_ids)
                )
            ).all()
        )
        missing_qids = [qid for qid in query_ids if qid not in found_qids]
        if missing_qids:
            raise ValidationError(
                f"Evidence reference query_ids {missing_qids} do not exist in audit id={audit_id}."
            )

    response_ids = evidence_json.get("response_ids") or []
    if response_ids:
        found_rids = set(
            session.scalars(
                select(AIResponse.id).where(
                    AIResponse.audit_id == audit_id, AIResponse.id.in_(response_ids)
                )
            ).all()
        )
        missing_rids = [rid for rid in response_ids if rid not in found_rids]
        if missing_rids:
            raise ValidationError(
                f"Evidence reference response_ids {missing_rids} do not exist in audit id={audit_id}."
            )

    citation_ids = evidence_json.get("citation_ids") or []
    if citation_ids:
        found_cids = set(
            session.scalars(
                select(Citation.id)
                .join(AIResponse, Citation.response_id == AIResponse.id)
                .where(AIResponse.audit_id == audit_id, Citation.id.in_(citation_ids))
            ).all()
        )
        missing_cids = [cid for cid in citation_ids if cid not in found_cids]
        if missing_cids:
            raise ValidationError(
                f"Evidence reference citation_ids {missing_cids} do not exist in audit id={audit_id}."
            )


def generate_recommendations(
    session: Session,
    audit_id: int,
    filters: AnalyticsFilter | None = None,
    *,
    preserve_reviewed: bool = True,
) -> list[Recommendation]:
    """Generate evidence-linked GEO/AEO recommendations from existing analytics outputs."""
    get_audit(session, audit_id)
    flt = filters or AnalyticsFilter()

    metrics_summary = metrics_service.calculate_visibility_metrics(session, audit_id, flt)
    comp_report = competitor_service.analyze_competitors(session, audit_id, flt)
    cit_report = citation_service.analyze_citations(session, audit_id, flt)

    target_brand = session.scalar(
        select(Brand)
        .where(
            Brand.audit_id == audit_id,
            Brand.is_target.is_(True),
            Brand.is_archived.is_(False),
        )
        .order_by(Brand.id.asc())
    )

    # Clear prior unreviewed/open generated recommendations so re-runs stay idempotent
    # and preserve human-reviewed recommendations without creating duplicate titles.
    existing_recs = session.scalars(
        select(Recommendation).where(Recommendation.audit_id == audit_id)
    ).all()
    preserved_titles: set[str] = set()
    for rec in existing_recs:
        if preserve_reviewed and rec.status != "open":
            preserved_titles.add(rec.title.strip().lower())
            continue
        session.delete(rec)
    session.flush()

    filtered_responses = load_filtered_responses(session, audit_id, flt)

    sample_size = metrics_summary.sample_size
    provenance_scope = metrics_summary.provenance_scope
    strength = _compute_evidence_strength(sample_size, provenance_scope)
    drafts: list[RecommendationCreate] = []

    # 1. Competitor visibility gap queries (competitors appear, target brand absent)
    if comp_report.visibility_gaps:
        gap_qids = [g.query_id for g in comp_report.visibility_gaps]
        top_competitors = sorted(
            {c for g in comp_report.visibility_gaps for c in g.competitors_present}
        )
        drafts.append(
            RecommendationCreate(
                title="Close competitor visibility gaps on high-intent queries",
                issue_summary=(
                    f"Target brand was absent in {len(gap_qids)} audited query/queries where "
                    f"competitors ({', '.join(top_competitors)}) appeared (n={sample_size} responses)."
                ),
                recommended_action=(
                    "Publish dedicated, structured landing pages and factual Q&A sections directly "
                    "answering the uncovered customer-intent queries with clear use-case fit and verifiable specs."
                ),
                business_relevance=(
                    "Prospective buyers asking category evaluation questions currently encounter "
                    "competitors without seeing the target brand as an option."
                ),
                target_metric="query_coverage",
                priority="high",
                evidence_strength=strength,
                brand_id=target_brand.id if target_brand else None,
                evidence_json={
                    "query_ids": gap_qids,
                    "competitors_present": top_competitors,
                    "sample_size": sample_size,
                    "provenance_scope": provenance_scope,
                },
            )
        )

    # 2. Target brand absent or low mention rate across collected responses
    if (
        target_brand is not None
        and metrics_summary.brand_mention_rate is not None
        and metrics_summary.brand_mention_rate.is_defined
        and metrics_summary.brand_mention_rate.value < 50.0
    ):
        uncovered_qids = [
            row.query_id
            for row in comp_report.query_presence_matrix
            if not row.target_brand_present
        ]
        drafts.append(
            RecommendationCreate(
                title="Strengthen core entity discoverability across audited customer queries",
                issue_summary=(
                    f"{target_brand.name} had a Brand Mention Rate of "
                    f"{metrics_summary.brand_mention_rate.value}% "
                    f"({int(metrics_summary.brand_mention_rate.numerator)}/{sample_size} responses)."
                ),
                recommended_action=(
                    "Clarify core category positioning, product capabilities, and structured schema "
                    "markup (Organization, Product, FAQPage) on canonical website pages."
                ),
                business_relevance=(
                    "Low baseline mention rates reduce top-of-funnel awareness among buyers using "
                    "AI assistants for initial research."
                ),
                target_metric="brand_mention_rate",
                priority="high" if metrics_summary.brand_mention_rate.value < 25.0 else "medium",
                evidence_strength=strength,
                brand_id=target_brand.id,
                evidence_json={
                    "brand_id": target_brand.id,
                    "query_ids": uncovered_qids,
                    "metric_snapshot": {
                        "metric_name": "brand_mention_rate",
                        "value": metrics_summary.brand_mention_rate.value,
                        "sample_size": sample_size,
                    },
                    "provenance_scope": provenance_scope,
                },
            )
        )

    # 3. Missing comparison or informational FAQ content opportunities
    if target_brand is not None:
        weak_intents = [
            s
            for s in comp_report.intent_comparison
            if s.slice_key in {"comparison", "informational"}
            and s.entity_mention_rates.get(target_brand.name, 0.0) < 50.0
        ]
        if weak_intents:
            weak_keys = [s.slice_key for s in weak_intents]
            related_qids = [
                row.query_id
                for row in comp_report.query_presence_matrix
                if row.intent_category in weak_keys and not row.target_brand_present
            ]
            drafts.append(
                RecommendationCreate(
                    title="Publish structured comparison and FAQ documentation",
                    issue_summary=(
                        f"{target_brand.name} showed low visibility (<50%) in "
                        f"{', '.join(weak_keys)} intent queries within the collected sample."
                    ),
                    recommended_action=(
                        "Create transparent head-to-head comparison pages and concise, factual FAQ "
                        "guides addressing common buyer evaluation criteria without promotional fluff."
                    ),
                    business_relevance=(
                        "Comparison and informational queries directly inform shortlist creation "
                        "during B2B commercial investigation."
                    ),
                    target_metric="brand_recommendation_rate",
                    priority="medium",
                    evidence_strength=strength,
                    brand_id=target_brand.id,
                    evidence_json={
                        "brand_id": target_brand.id,
                        "query_ids": related_qids,
                        "intent_slices": weak_keys,
                        "sample_size": sample_size,
                        "provenance_scope": provenance_scope,
                    },
                )
            )

    # 4. Weak/unclear brand profile or inconsistent entity metadata
    if target_brand is not None:
        profile_gaps: list[str] = []
        if not target_brand.description or len(target_brand.description.strip()) < 30:
            profile_gaps.append("concise product/service description is missing or under 30 characters")
        if not target_brand.aliases_json:
            profile_gaps.append("no brand aliases are documented")
        if not target_brand.target_audience:
            profile_gaps.append("target audience is not specified")
        if profile_gaps:
            drafts.append(
                RecommendationCreate(
                    title="Standardize brand entity profile and product messaging",
                    issue_summary=(
                        f"Supplied profile for {target_brand.name} has entity-definition gaps: "
                        f"{'; '.join(profile_gaps)}."
                    ),
                    recommended_action=(
                        "Define a consistent one-paragraph product description, canonical naming/aliases, "
                        "and target-audience positioning across your website, About page, and public profiles."
                    ),
                    business_relevance=(
                        "Consistent entity descriptions reduce ambiguity when AI systems and users "
                        "associate your brand with its primary category."
                    ),
                    target_metric="brand_mention_rate",
                    priority="medium",
                    evidence_strength="preliminary",
                    brand_id=target_brand.id,
                    evidence_json={
                        "brand_id": target_brand.id,
                        "profile_gaps": profile_gaps,
                    },
                )
            )

    # 5. Limited third-party / review source citations in the collected sample
    if sample_size > 0:
        has_third_party_review = any(
            d.source_type_inferred in {"inferred:review_or_directory", "inferred:community_or_ugc"}
            for d in cit_report.by_domain
        )
        if not has_third_party_review:
            actual_citation_ids = sorted(
                {c.id for r in filtered_responses for c in r.citations if c.is_valid_url}
            )
            issue_msg = (
                f"Across {sample_size} collected responses, no valid URL citations appeared at all."
                if cit_report.total_citations == 0
                else (
                    f"Across {sample_size} collected responses ({cit_report.total_citations} total "
                    "citations), no independent review directory or community domains were cited."
                )
            )
            evidence_payload: dict[str, Any] = {
                "brand_id": target_brand.id if target_brand else None,
                "metric_snapshot": {
                    "metric_name": "citation_frequency",
                    "total_citations": cit_report.total_citations,
                    "sample_size": sample_size,
                },
                "provenance_scope": provenance_scope,
            }
            if actual_citation_ids:
                evidence_payload["citation_ids"] = actual_citation_ids
            drafts.append(
                RecommendationCreate(
                    title="Build credible third-party and independent review presence",
                    issue_summary=issue_msg,
                    recommended_action=(
                        "Keep independent software review profiles, technical documentation, and "
                        "verified customer case studies up to date on reputable industry directories."
                    ),
                    business_relevance=(
                        "Third-party corroboration provides external evidence that buyers and answer "
                        "engines frequently consult alongside brand-owned pages."
                    ),
                    target_metric="citation_frequency",
                    priority="medium" if cit_report.total_citations > 0 else "low",
                    evidence_strength=strength,
                    brand_id=target_brand.id if target_brand else None,
                    evidence_json=evidence_payload,
                )
            )

    # 6. Negative or cautionary mentions observed for the target brand (respects active filters)
    if target_brand is not None:
        neg_response_ids = sorted(
            {
                r.id
                for r in filtered_responses
                for m in r.brand_mentions
                if m.brand_id == target_brand.id and m.mention_type == "negative_or_cautionary"
            }
        )
        if neg_response_ids:
            drafts.append(
                RecommendationCreate(
                    title="Address recurring cautionary themes observed in AI answers",
                    issue_summary=(
                        f"{target_brand.name} received negative or cautionary framing in "
                        f"{len(neg_response_ids)} collected response(s)."
                    ),
                    recommended_action=(
                        "Audit the cited weaknesses (e.g., pricing clarity, support SLAs, or feature "
                        "constraints) and publish transparent documentation clarifying current capabilities."
                    ),
                    business_relevance=(
                        "Unaddressed cautionary narratives can discourage prospects during late-stage "
                        "vendor evaluation."
                    ),
                    target_metric="brand_recommendation_rate",
                    priority="high",
                    evidence_strength=strength,
                    brand_id=target_brand.id,
                    evidence_json={
                        "brand_id": target_brand.id,
                        "response_ids": neg_response_ids,
                        "sample_size": sample_size,
                        "provenance_scope": provenance_scope,
                    },
                )
            )

    created: list[Recommendation] = []
    for draft in drafts:
        if draft.title.strip().lower() in preserved_titles:
            continue
        created.append(create_recommendation(session, audit_id, draft))
    return created


def create_recommendation(
    session: Session, audit_id: int, payload: RecommendationCreate
) -> Recommendation:
    """Create a recommendation after validating all evidence references belong to the audit."""
    get_audit(session, audit_id)
    if payload.brand_id is not None:
        brand = session.get(Brand, payload.brand_id)
        if brand is None or brand.audit_id != audit_id:
            raise ValidationError(
                f"Brand id={payload.brand_id} does not belong to audit id={audit_id}."
            )

    validate_evidence_references(session, audit_id, payload.evidence_json)

    rec = Recommendation(
        audit_id=audit_id,
        brand_id=payload.brand_id,
        title=payload.title,
        issue_summary=payload.issue_summary,
        recommended_action=payload.recommended_action,
        business_relevance=payload.business_relevance,
        target_metric=payload.target_metric,
        priority=payload.priority,
        evidence_strength=payload.evidence_strength,
        evidence_json=payload.evidence_json,
        status="open",
        review_notes=payload.review_notes,
    )
    session.add(rec)
    session.flush()
    return rec


def get_recommendation(session: Session, recommendation_id: int) -> Recommendation:
    """Fetch a recommendation by ID or raise NotFoundError."""
    rec = session.get(Recommendation, recommendation_id)
    if rec is None:
        raise NotFoundError(f"Recommendation with id={recommendation_id} not found.")
    return rec


def list_recommendations(
    session: Session,
    audit_id: int,
    *,
    priority: str | None = None,
    status: str | None = None,
    include_dismissed: bool = True,
) -> list[Recommendation]:
    """List recommendations for an audit with optional priority and status filters."""
    get_audit(session, audit_id)
    stmt = select(Recommendation).where(Recommendation.audit_id == audit_id)

    if priority is not None:
        p_norm = priority.strip().lower()
        if p_norm not in PRIORITY_VALUES:
            raise ValidationError(
                f"Invalid priority '{priority}'. Must be one of {PRIORITY_VALUES}."
            )
        stmt = stmt.where(Recommendation.priority == p_norm)

    if status is not None:
        s_norm = status.strip().lower()
        if s_norm not in RECOMMENDATION_STATUSES:
            raise ValidationError(
                f"Invalid status '{status}'. Must be one of {RECOMMENDATION_STATUSES}."
            )
        stmt = stmt.where(Recommendation.status == s_norm)
    elif not include_dismissed:
        stmt = stmt.where(Recommendation.status != "dismissed")

    stmt = stmt.order_by(Recommendation.id.asc())
    return list(session.scalars(stmt).all())


def update_recommendation(
    session: Session, recommendation_id: int, payload: RecommendationUpdate
) -> Recommendation:
    """Edit a recommendation's text, priority, status, or evidence references."""
    rec = get_recommendation(session, recommendation_id)
    updates = payload.model_dump(exclude_unset=True)

    if "evidence_json" in updates and updates["evidence_json"] is not None:
        validate_evidence_references(session, rec.audit_id, updates["evidence_json"])

    for field, value in updates.items():
        setattr(rec, field, value)

    session.flush()
    return rec


def dismiss_recommendation(
    session: Session, recommendation_id: int, review_notes: str | None = None
) -> Recommendation:
    """Mark a recommendation as dismissed with optional reviewer rationale."""
    rec = get_recommendation(session, recommendation_id)
    rec.status = "dismissed"
    if review_notes is not None:
        rec.review_notes = review_notes
    session.flush()
    return rec


def export_recommendations_csv(
    session: Session, audit_id: int, *, include_dismissed: bool = False
) -> str:
    """Export audit recommendations and their evidence links to CSV."""
    recs = list_recommendations(session, audit_id, include_dismissed=include_dismissed)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=RECOMMENDATION_CSV_COLUMNS)
    writer.writeheader()
    for r in recs:
        writer.writerow(
            {
                "id": r.id,
                "title": r.title,
                "priority": r.priority,
                "status": r.status,
                "evidence_strength": r.evidence_strength,
                "target_metric": r.target_metric,
                "issue_summary": r.issue_summary,
                "recommended_action": r.recommended_action,
                "business_relevance": r.business_relevance,
                "evidence_json": json.dumps(r.evidence_json, sort_keys=True),
                "review_notes": r.review_notes or "",
            }
        )
    return buffer.getvalue()
