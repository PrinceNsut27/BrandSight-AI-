"""FastAPI routes for CSV and PDF client audit report exports."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy.orm import Session

from app.api.routes.analytics import _build_filter
from app.db.session import get_db
from app.services import reporting_service

router = APIRouter(prefix="/api/v1", tags=["Audit Reports"])


@router.get("/audits/{audit_id}/reports/csv/{report_type}", response_class=PlainTextResponse)
def export_audit_csv_report(
    audit_id: int,
    report_type: str,
    platform_id: int | None = None,
    intent_category: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    provenance: str | None = None,
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    flt = _build_filter(platform_id, intent_category, date_from, date_to, provenance)
    csv_text = reporting_service.export_csv_by_type(db, audit_id, report_type, flt)
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="audit_{audit_id}_{report_type}.csv"'
        },
    )


@router.get("/audits/{audit_id}/reports/pdf")
def export_audit_pdf_report(
    audit_id: int,
    platform_id: int | None = None,
    intent_category: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    provenance: str | None = None,
    db: Session = Depends(get_db),
) -> Response:
    flt = _build_filter(platform_id, intent_category, date_from, date_to, provenance)
    pdf_bytes = reporting_service.generate_audit_pdf_bytes(db, audit_id, flt)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="brandsight_audit_{audit_id}_report.pdf"'
        },
    )
