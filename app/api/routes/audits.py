"""FastAPI routes for Audits, Target Brands, and Competitors."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas import (
    AuditCreate,
    AuditRead,
    AuditUpdate,
    BrandCreate,
    BrandRead,
    BrandUpdate,
    CompetitorCreate,
    CompetitorRead,
    CompetitorReadiness,
    CompetitorUpdate,
    PaginatedResponse,
)
from app.services import audit_service

router = APIRouter(prefix="/api/v1", tags=["Audits, Brands & Competitors"])


@router.post("/audits", response_model=AuditRead, status_code=status.HTTP_201_CREATED)
def create_audit_endpoint(payload: AuditCreate, db: Session = Depends(get_db)) -> AuditRead:
    audit = audit_service.create_audit(db, payload)
    db.commit()
    return AuditRead.model_validate(audit)


@router.get("/audits", response_model=PaginatedResponse[AuditRead])
def list_audits_endpoint(
    include_archived: bool = False,
    status_filter: str | None = Query(default=None, alias="status"),
    is_demo: bool | None = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedResponse[AuditRead]:
    rows = audit_service.list_audits(
        db, include_archived=include_archived, status=status_filter, is_demo=is_demo
    )
    total = len(rows)
    page = rows[offset : offset + limit]
    return PaginatedResponse(
        items=[AuditRead.model_validate(r) for r in page],
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + limit) < total,
    )


@router.get("/audits/{audit_id}", response_model=AuditRead)
def get_audit_endpoint(audit_id: int, db: Session = Depends(get_db)) -> AuditRead:
    return AuditRead.model_validate(audit_service.get_audit(db, audit_id))


@router.patch("/audits/{audit_id}", response_model=AuditRead)
def update_audit_endpoint(
    audit_id: int, payload: AuditUpdate, db: Session = Depends(get_db)
) -> AuditRead:
    audit = audit_service.update_audit(db, audit_id, payload)
    db.commit()
    return AuditRead.model_validate(audit)


@router.post("/audits/{audit_id}/archive", response_model=AuditRead)
def archive_audit_endpoint(audit_id: int, db: Session = Depends(get_db)) -> AuditRead:
    audit = audit_service.archive_audit(db, audit_id)
    db.commit()
    return AuditRead.model_validate(audit)


# ---- Brands ----


@router.post(
    "/audits/{audit_id}/brands",
    response_model=BrandRead,
    status_code=status.HTTP_201_CREATED,
)
def create_brand_endpoint(
    audit_id: int, payload: BrandCreate, db: Session = Depends(get_db)
) -> BrandRead:
    brand = audit_service.create_brand(db, audit_id, payload)
    db.commit()
    return BrandRead.model_validate(brand)


@router.get("/audits/{audit_id}/brands", response_model=list[BrandRead])
def list_brands_endpoint(
    audit_id: int,
    include_archived: bool = False,
    db: Session = Depends(get_db),
) -> list[BrandRead]:
    brands = audit_service.list_brands(db, audit_id, include_archived=include_archived)
    return [BrandRead.model_validate(b) for b in brands]


@router.get("/brands/{brand_id}", response_model=BrandRead)
def get_brand_endpoint(brand_id: int, db: Session = Depends(get_db)) -> BrandRead:
    return BrandRead.model_validate(audit_service.get_brand(db, brand_id))


@router.patch("/brands/{brand_id}", response_model=BrandRead)
def update_brand_endpoint(
    brand_id: int, payload: BrandUpdate, db: Session = Depends(get_db)
) -> BrandRead:
    brand = audit_service.update_brand(db, brand_id, payload)
    db.commit()
    return BrandRead.model_validate(brand)


@router.post("/brands/{brand_id}/archive", response_model=BrandRead)
def archive_brand_endpoint(brand_id: int, db: Session = Depends(get_db)) -> BrandRead:
    brand = audit_service.archive_brand(db, brand_id)
    db.commit()
    return BrandRead.model_validate(brand)


# ---- Competitors ----


@router.post(
    "/audits/{audit_id}/competitors",
    response_model=CompetitorRead,
    status_code=status.HTTP_201_CREATED,
)
def create_competitor_endpoint(
    audit_id: int, payload: CompetitorCreate, db: Session = Depends(get_db)
) -> CompetitorRead:
    comp = audit_service.create_competitor(db, audit_id, payload)
    db.commit()
    return CompetitorRead.model_validate(comp)


@router.get("/audits/{audit_id}/competitors", response_model=list[CompetitorRead])
def list_competitors_endpoint(
    audit_id: int,
    include_archived: bool = False,
    db: Session = Depends(get_db),
) -> list[CompetitorRead]:
    comps = audit_service.list_competitors(db, audit_id, include_archived=include_archived)
    return [CompetitorRead.model_validate(c) for c in comps]


@router.get(
    "/audits/{audit_id}/competitors/readiness", response_model=CompetitorReadiness
)
def check_competitor_readiness_endpoint(
    audit_id: int, db: Session = Depends(get_db)
) -> CompetitorReadiness:
    return audit_service.check_competitor_readiness(db, audit_id)


@router.get("/competitors/{competitor_id}", response_model=CompetitorRead)
def get_competitor_endpoint(competitor_id: int, db: Session = Depends(get_db)) -> CompetitorRead:
    return CompetitorRead.model_validate(audit_service.get_competitor(db, competitor_id))


@router.patch("/competitors/{competitor_id}", response_model=CompetitorRead)
def update_competitor_endpoint(
    competitor_id: int, payload: CompetitorUpdate, db: Session = Depends(get_db)
) -> CompetitorRead:
    comp = audit_service.update_competitor(db, competitor_id, payload)
    db.commit()
    return CompetitorRead.model_validate(comp)


@router.delete("/competitors/{competitor_id}")
def remove_competitor_endpoint(
    competitor_id: int, db: Session = Depends(get_db)
) -> dict[str, str]:
    action = audit_service.remove_competitor(db, competitor_id)
    db.commit()
    return {"status": action}
