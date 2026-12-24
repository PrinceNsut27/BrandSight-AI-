"""FastAPI routes for Analysis Execution, Visibility Metrics, Competitors, and Citations."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.enums import INTENT_CATEGORIES, PROVENANCE_VALUES
from app.schemas import (
    AnalyticsFilter,
    AuditVisibilitySummary,
    BrandMentionRead,
    BrandMentionReview,
    CitationExtractionSummary,
    CitationIntelligenceReport,
    CompetitorIntelligenceReport,
    DetectionRunSummary,
)
from app.services import (
    citation_service,
    competitor_service,
    detection_service,
    metrics_service,
    recommendation_service,
)
from app.services.exceptions import ValidationError

router = APIRouter(prefix="/api/v1", tags=["Analytics & Intelligence"])


class AnalyzeAuditRequest(BaseModel):
    preserve_human_reviewed: bool = True
    generate_recommendations: bool = True


class AnalyzeAuditResponse(BaseModel):
    detection: DetectionRunSummary
    citations: CitationExtractionSummary
    metrics_persisted: int
    recommendations_generated: int


def _build_filter(
    platform_id: int | None = None,
    intent_category: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    provenance: str | None = None,
) -> AnalyticsFilter:
    if intent_category is not None and intent_category not in INTENT_CATEGORIES:
        raise ValidationError(
            f"Invalid intent_category '{intent_category}'. Must be one of {INTENT_CATEGORIES}."
        )
    if provenance is not None and provenance not in PROVENANCE_VALUES:
        raise ValidationError(
            f"Invalid provenance '{provenance}'. Must be one of {PROVENANCE_VALUES}."
        )
    return AnalyticsFilter(
        platform_id=platform_id,
        intent_category=intent_category,  # type: ignore[arg-type]
        date_from=date_from,
        date_to=date_to,
        provenance=provenance,  # type: ignore[arg-type]
    )


@router.post("/audits/{audit_id}/analyze", response_model=AnalyzeAuditResponse)
def run_audit_analysis_endpoint(
    audit_id: int,
    payload: AnalyzeAuditRequest = AnalyzeAuditRequest(),
    db: Session = Depends(get_db),
) -> AnalyzeAuditResponse:
    det = detection_service.detect_mentions_for_audit(
        db, audit_id, preserve_human_reviewed=payload.preserve_human_reviewed
    )
    cit = citation_service.extract_citations_for_audit(db, audit_id)
    persisted = metrics_service.persist_visibility_metrics(db, audit_id)
    recs_count = 0
    if payload.generate_recommendations:
        recs = recommendation_service.generate_recommendations(db, audit_id)
        recs_count = len(recs)
    db.commit()
    return AnalyzeAuditResponse(
        detection=det,
        citations=cit,
        metrics_persisted=len(persisted),
        recommendations_generated=recs_count,
    )


@router.get(
    "/audits/{audit_id}/mentions/review-queue",
    response_model=list[BrandMentionRead],
)
def list_review_queue_endpoint(
    audit_id: int, db: Session = Depends(get_db)
) -> list[BrandMentionRead]:
    rows = detection_service.list_mentions_needing_review(db, audit_id)
    return [BrandMentionRead.model_validate(r) for r in rows]


@router.post("/mentions/{mention_id}/review", response_model=BrandMentionRead)
def review_mention_endpoint(
    mention_id: int, payload: BrandMentionReview, db: Session = Depends(get_db)
) -> BrandMentionRead:
    updated = detection_service.review_mention(db, mention_id, payload)
    db.commit()
    return BrandMentionRead.model_validate(updated)


@router.get("/audits/{audit_id}/metrics", response_model=AuditVisibilitySummary)
def get_visibility_metrics_endpoint(
    audit_id: int,
    platform_id: int | None = None,
    intent_category: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    provenance: str | None = None,
    db: Session = Depends(get_db),
) -> AuditVisibilitySummary:
    flt = _build_filter(platform_id, intent_category, date_from, date_to, provenance)
    return metrics_service.calculate_visibility_metrics(db, audit_id, flt)


@router.get(
    "/audits/{audit_id}/competitors/intelligence",
    response_model=CompetitorIntelligenceReport,
)
def get_competitor_intelligence_endpoint(
    audit_id: int,
    platform_id: int | None = None,
    intent_category: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    provenance: str | None = None,
    db: Session = Depends(get_db),
) -> CompetitorIntelligenceReport:
    flt = _build_filter(platform_id, intent_category, date_from, date_to, provenance)
    return competitor_service.analyze_competitors(db, audit_id, flt)


@router.get("/audits/{audit_id}/citations", response_model=CitationIntelligenceReport)
def get_citation_intelligence_endpoint(
    audit_id: int,
    platform_id: int | None = None,
    intent_category: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    provenance: str | None = None,
    db: Session = Depends(get_db),
) -> CitationIntelligenceReport:
    flt = _build_filter(platform_id, intent_category, date_from, date_to, provenance)
    return citation_service.analyze_citations(db, audit_id, flt)
