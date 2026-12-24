"""FastAPI routes for AI Platforms, Response Collection, and CSV Import."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas import (
    AIResponseCreate,
    AIResponseRead,
    PaginatedResponse,
    ResponseCSVImportResult,
)
from app.services import response_service

router = APIRouter(prefix="/api/v1", tags=["AI Responses & Platforms"])


class AIPlatformRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    provider: str
    default_model: str | None
    website_url: str | None
    is_active: bool


class ResponseCSVImportRequest(BaseModel):
    csv_content: str = Field(..., min_length=1)
    source_file: str | None = None


@router.get("/platforms", response_model=list[AIPlatformRead])
def list_platforms_endpoint(
    active_only: bool = True, db: Session = Depends(get_db)
) -> list[AIPlatformRead]:
    rows = response_service.list_platforms(db, active_only=active_only)
    return [AIPlatformRead.model_validate(r) for r in rows]


@router.get("/responses/csv-template", response_class=PlainTextResponse)
def download_response_csv_template() -> PlainTextResponse:
    return PlainTextResponse(
        content=response_service.get_response_csv_template(),
        media_type="text/csv",
    )


@router.post(
    "/audits/{audit_id}/responses",
    response_model=AIResponseRead,
    status_code=status.HTTP_201_CREATED,
)
def create_response_endpoint(
    audit_id: int, payload: AIResponseCreate, db: Session = Depends(get_db)
) -> AIResponseRead:
    record = response_service.create_response(db, audit_id, payload)
    db.commit()
    return AIResponseRead.model_validate(record)


@router.get(
    "/audits/{audit_id}/responses",
    response_model=PaginatedResponse[AIResponseRead],
)
def list_responses_endpoint(
    audit_id: int,
    query_id: int | None = None,
    platform_id: int | None = None,
    provenance: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedResponse[AIResponseRead]:
    rows = response_service.list_responses(
        db,
        audit_id,
        query_id=query_id,
        platform_id=platform_id,
        provenance=provenance,
    )
    total = len(rows)
    page = rows[offset : offset + limit]
    return PaginatedResponse(
        items=[AIResponseRead.model_validate(r) for r in page],
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + limit) < total,
    )


@router.get("/responses/{response_id}", response_model=AIResponseRead)
def get_response_endpoint(
    response_id: int, db: Session = Depends(get_db)
) -> AIResponseRead:
    return AIResponseRead.model_validate(response_service.get_response(db, response_id))


@router.post(
    "/audits/{audit_id}/responses/import-csv",
    response_model=ResponseCSVImportResult,
)
def import_responses_csv_endpoint(
    audit_id: int, payload: ResponseCSVImportRequest, db: Session = Depends(get_db)
) -> ResponseCSVImportResult:
    result = response_service.import_responses_csv(
        db, audit_id, payload.csv_content, source_file=payload.source_file
    )
    db.commit()
    return result
