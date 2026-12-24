"""FastAPI routes for Evidence-Linked GEO/AEO Recommendations."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas import (
    AnalyticsFilter,
    PaginatedResponse,
    RecommendationCreate,
    RecommendationDismiss,
    RecommendationRead,
    RecommendationUpdate,
)
from app.services import recommendation_service

router = APIRouter(prefix="/api/v1", tags=["GEO/AEO Recommendations"])


@router.post(
    "/audits/{audit_id}/recommendations/generate",
    response_model=list[RecommendationRead],
    status_code=status.HTTP_201_CREATED,
)
def generate_recommendations_endpoint(
    audit_id: int,
    provenance: str | None = None,
    preserve_reviewed: bool = True,
    db: Session = Depends(get_db),
) -> list[RecommendationRead]:
    flt = AnalyticsFilter(provenance=provenance) if provenance else None  # type: ignore[arg-type]
    rows = recommendation_service.generate_recommendations(
        db, audit_id, flt, preserve_reviewed=preserve_reviewed
    )
    db.commit()
    return [RecommendationRead.model_validate(r) for r in rows]


@router.post(
    "/audits/{audit_id}/recommendations",
    response_model=RecommendationRead,
    status_code=status.HTTP_201_CREATED,
)
def create_recommendation_endpoint(
    audit_id: int, payload: RecommendationCreate, db: Session = Depends(get_db)
) -> RecommendationRead:
    rec = recommendation_service.create_recommendation(db, audit_id, payload)
    db.commit()
    return RecommendationRead.model_validate(rec)


@router.get(
    "/audits/{audit_id}/recommendations",
    response_model=PaginatedResponse[RecommendationRead],
)
def list_recommendations_endpoint(
    audit_id: int,
    priority: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    include_dismissed: bool = True,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedResponse[RecommendationRead]:
    rows = recommendation_service.list_recommendations(
        db,
        audit_id,
        priority=priority,
        status=status_filter,
        include_dismissed=include_dismissed,
    )
    total = len(rows)
    page = rows[offset : offset + limit]
    return PaginatedResponse(
        items=[RecommendationRead.model_validate(r) for r in page],
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + limit) < total,
    )


@router.get("/recommendations/{recommendation_id}", response_model=RecommendationRead)
def get_recommendation_endpoint(
    recommendation_id: int, db: Session = Depends(get_db)
) -> RecommendationRead:
    return RecommendationRead.model_validate(
        recommendation_service.get_recommendation(db, recommendation_id)
    )


@router.patch("/recommendations/{recommendation_id}", response_model=RecommendationRead)
def update_recommendation_endpoint(
    recommendation_id: int,
    payload: RecommendationUpdate,
    db: Session = Depends(get_db),
) -> RecommendationRead:
    rec = recommendation_service.update_recommendation(db, recommendation_id, payload)
    db.commit()
    return RecommendationRead.model_validate(rec)


@router.post(
    "/recommendations/{recommendation_id}/dismiss",
    response_model=RecommendationRead,
)
def dismiss_recommendation_endpoint(
    recommendation_id: int,
    payload: RecommendationDismiss = RecommendationDismiss(),
    db: Session = Depends(get_db),
) -> RecommendationRead:
    rec = recommendation_service.dismiss_recommendation(
        db, recommendation_id, review_notes=payload.review_notes
    )
    db.commit()
    return RecommendationRead.model_validate(rec)


@router.get(
    "/audits/{audit_id}/recommendations/export-csv",
    response_class=PlainTextResponse,
)
def export_recommendations_csv_endpoint(
    audit_id: int,
    include_dismissed: bool = False,
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    csv_text = recommendation_service.export_recommendations_csv(
        db, audit_id, include_dismissed=include_dismissed
    )
    return PlainTextResponse(content=csv_text, media_type="text/csv")
