"""Shared query-filtering and provenance helpers for all analytics services."""

from __future__ import annotations

from datetime import timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import AIResponse, SearchQuery
from app.schemas.analytics import AnalyticsFilter
from app.services.audit_service import get_audit

SMALL_SAMPLE_THRESHOLD = 10


def load_filtered_responses(
    session: Session,
    audit_id: int,
    filters: AnalyticsFilter | None = None,
) -> list[AIResponse]:
    """Load valid collected responses for an audit respecting all analytics filters."""
    get_audit(session, audit_id)
    flt = filters or AnalyticsFilter()

    stmt = (
        select(AIResponse)
        .join(SearchQuery, AIResponse.query_id == SearchQuery.id)
        .options(
            selectinload(AIResponse.query),
            selectinload(AIResponse.platform),
            selectinload(AIResponse.brand_mentions),
            selectinload(AIResponse.citations),
        )
        .where(AIResponse.audit_id == audit_id)
    )

    if flt.platform_id is not None:
        stmt = stmt.where(AIResponse.platform_id == flt.platform_id)
    if flt.intent_category is not None:
        stmt = stmt.where(SearchQuery.intent_category == flt.intent_category)
    if flt.provenance is not None:
        stmt = stmt.where(AIResponse.provenance == flt.provenance)
    if flt.date_from is not None:
        dt_from = flt.date_from
        if dt_from.tzinfo is None:
            dt_from = dt_from.replace(tzinfo=timezone.utc)
        stmt = stmt.where(AIResponse.collected_at >= dt_from)
    if flt.date_to is not None:
        dt_to = flt.date_to
        if dt_to.tzinfo is None:
            dt_to = dt_to.replace(tzinfo=timezone.utc)
        stmt = stmt.where(AIResponse.collected_at <= dt_to)

    stmt = stmt.order_by(AIResponse.collected_at.asc(), AIResponse.id.asc())
    rows = list(session.scalars(stmt).all())
    # Defensively exclude any blank/invalid response texts
    return [r for r in rows if r.response_text and r.response_text.strip()]


def determine_provenance_scope(
    responses: list[AIResponse], requested_provenance: str | None = None
) -> str:
    """Return the exact provenance scope represented by the filtered responses."""
    if requested_provenance is not None:
        return requested_provenance
    distinct = {r.provenance for r in responses}
    if not distinct:
        return "all"
    if len(distinct) == 1:
        return next(iter(distinct))
    return "mixed"


def build_sample_caveats(responses: list[AIResponse], provenance_scope: str) -> list[str]:
    """Generate honest sample-size and provenance caveats for analytics outputs."""
    caveats: list[str] = []
    n = len(responses)
    if n == 0:
        caveats.append("No collected responses match the current filters (denominator = 0).")
        return caveats

    if n < SMALL_SAMPLE_THRESHOLD:
        caveats.append(
            f"Small sample size (n={n} responses; recommended >= {SMALL_SAMPLE_THRESHOLD}). "
            "Treat results as directional observations only; do not generalize or infer causation."
        )

    if provenance_scope == "synthetic_demo":
        caveats.append(
            "Dataset contains synthetic_demo responses only. Do not present as live AI observations."
        )
    elif provenance_scope == "mixed":
        provs = sorted({r.provenance for r in responses})
        caveats.append(
            f"Responses mix multiple provenance types ({', '.join(provs)}). "
            "Filter by provenance before comparing or reporting to clients."
        )

    return caveats
