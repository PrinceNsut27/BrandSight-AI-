"""FastAPI routes for Customer-Intent Search Queries, CSV import/export, and demo queries."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas import (
    DemoQuerySeedResult,
    PaginatedResponse,
    QueryCSVImportResult,
    SearchQueryCreate,
    SearchQueryRead,
    SearchQueryUpdate,
)
from app.services import query_service

router = APIRouter(prefix="/api/v1", tags=["Search Queries"])


class QueryCSVImportRequest(BaseModel):
    csv_content: str = Field(..., min_length=1)
    brand_id: int | None = None


class DemoQuerySeedRequest(BaseModel):
    industry: str = "B2B SaaS Analytics"
    brand_name: str = "Acme Analytics"
    competitor_name: str = "MetricPulse"
    region: str = "United States"
    brand_id: int | None = None


@router.post(
    "/audits/{audit_id}/queries",
    response_model=SearchQueryRead,
    status_code=status.HTTP_201_CREATED,
)
def create_query_endpoint(
    audit_id: int, payload: SearchQueryCreate, db: Session = Depends(get_db)
) -> SearchQueryRead:
    q = query_service.create_query(db, audit_id, payload)
    db.commit()
    return SearchQueryRead.model_validate(q)


@router.get("/audits/{audit_id}/queries", response_model=PaginatedResponse[SearchQueryRead])
def list_queries_endpoint(
    audit_id: int,
    intent_category: str | None = None,
    search: str | None = None,
    brand_id: int | None = None,
    category: str | None = None,
    is_demo: bool | None = None,
    include_archived: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedResponse[SearchQueryRead]:
    rows = query_service.list_queries(
        db,
        audit_id,
        intent_category=intent_category,
        search=search,
        brand_id=brand_id,
        category=category,
        is_demo=is_demo,
        include_archived=include_archived,
    )
    total = len(rows)
    page = rows[offset : offset + limit]
    return PaginatedResponse(
        items=[SearchQueryRead.model_validate(r) for r in page],
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + limit) < total,
    )


@router.get("/queries/{query_id}", response_model=SearchQueryRead)
def get_query_endpoint(query_id: int, db: Session = Depends(get_db)) -> SearchQueryRead:
    return SearchQueryRead.model_validate(query_service.get_query(db, query_id))


@router.patch("/queries/{query_id}", response_model=SearchQueryRead)
def update_query_endpoint(
    query_id: int, payload: SearchQueryUpdate, db: Session = Depends(get_db)
) -> SearchQueryRead:
    q = query_service.update_query(db, query_id, payload)
    db.commit()
    return SearchQueryRead.model_validate(q)


@router.delete("/queries/{query_id}")
def delete_or_archive_query_endpoint(
    query_id: int, db: Session = Depends(get_db)
) -> dict[str, str]:
    action = query_service.delete_or_archive_query(db, query_id)
    db.commit()
    return {"status": action}


@router.post("/audits/{audit_id}/queries/import-csv", response_model=QueryCSVImportResult)
def import_queries_csv_endpoint(
    audit_id: int, payload: QueryCSVImportRequest, db: Session = Depends(get_db)
) -> QueryCSVImportResult:
    result = query_service.import_queries_csv(
        db, audit_id, payload.csv_content, brand_id=payload.brand_id
    )
    db.commit()
    return result


@router.get("/audits/{audit_id}/queries/export-csv", response_class=PlainTextResponse)
def export_queries_csv_endpoint(
    audit_id: int,
    include_archived: bool = False,
    include_demo: bool = True,
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    csv_text = query_service.export_queries_csv(
        db, audit_id, include_archived=include_archived, include_demo=include_demo
    )
    return PlainTextResponse(content=csv_text, media_type="text/csv")


@router.post("/audits/{audit_id}/queries/seed-demo", response_model=DemoQuerySeedResult)
def seed_demo_queries_endpoint(
    audit_id: int, payload: DemoQuerySeedRequest, db: Session = Depends(get_db)
) -> DemoQuerySeedResult:
    result = query_service.seed_demo_queries(
        db,
        audit_id,
        industry=payload.industry,
        brand_name=payload.brand_name,
        competitor_name=payload.competitor_name,
        region=payload.region,
        brand_id=payload.brand_id,
    )
    db.commit()
    return result
