"""Service-layer business logic for the Customer-Intent Search Query Library."""

from __future__ import annotations

import csv
import io

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import AIResponse, Brand, SearchQuery
from app.models.enums import INTENT_CATEGORIES
from app.schemas.common import normalize_query_text
from app.schemas.query import (
    DemoQuerySeedResult,
    QueryCSVImportResult,
    QueryCSVRowError,
    SearchQueryCreate,
    SearchQueryUpdate,
)
from app.services.audit_service import get_audit
from app.services.exceptions import DuplicateError, NotFoundError, ValidationError

CSV_EXPORT_COLUMNS = [
    "query_text",
    "intent_category",
    "category",
    "persona",
    "region",
    "priority",
    "is_demo",
]

REQUIRED_CSV_COLUMNS = {"query_text", "intent_category"}


def _validate_brand_belongs_to_audit(
    session: Session, audit_id: int, brand_id: int | None
) -> None:
    if brand_id is None:
        return
    brand = session.get(Brand, brand_id)
    if brand is None or brand.audit_id != audit_id:
        raise ValidationError(
            f"Brand id={brand_id} does not exist in audit id={audit_id}."
        )


def create_query(
    session: Session, audit_id: int, payload: SearchQueryCreate
) -> SearchQuery:
    """Create a search query within an audit, preventing duplicates."""
    get_audit(session, audit_id)
    _validate_brand_belongs_to_audit(session, audit_id, payload.brand_id)

    normalized = normalize_query_text(payload.query_text)
    existing = session.scalar(
        select(SearchQuery).where(
            SearchQuery.audit_id == audit_id,
            SearchQuery.normalized_query == normalized,
        )
    )
    if existing is not None:
        raise DuplicateError(
            f"Query '{payload.query_text}' already exists in audit id={audit_id}."
        )

    query = SearchQuery(
        audit_id=audit_id,
        brand_id=payload.brand_id,
        query_text=payload.query_text,
        normalized_query=normalized,
        intent_category=payload.intent_category,
        category=payload.category,
        persona=payload.persona,
        region=payload.region,
        priority=payload.priority,
        is_demo=payload.is_demo,
        is_archived=False,
    )
    session.add(query)
    session.flush()
    return query


def get_query(session: Session, query_id: int) -> SearchQuery:
    """Fetch a search query by ID or raise NotFoundError."""
    query = session.get(SearchQuery, query_id)
    if query is None:
        raise NotFoundError(f"SearchQuery with id={query_id} not found.")
    return query


def list_queries(
    session: Session,
    audit_id: int,
    *,
    intent_category: str | None = None,
    search: str | None = None,
    brand_id: int | None = None,
    category: str | None = None,
    is_demo: bool | None = None,
    include_archived: bool = False,
) -> list[SearchQuery]:
    """List, search, and filter queries belonging to an audit."""
    get_audit(session, audit_id)
    stmt = select(SearchQuery).where(SearchQuery.audit_id == audit_id)

    if not include_archived:
        stmt = stmt.where(SearchQuery.is_archived.is_(False))

    if intent_category is not None:
        if intent_category not in INTENT_CATEGORIES:
            raise ValidationError(
                f"Invalid intent_category '{intent_category}'. "
                f"Must be one of {INTENT_CATEGORIES}."
            )
        stmt = stmt.where(SearchQuery.intent_category == intent_category)

    if brand_id is not None:
        stmt = stmt.where(SearchQuery.brand_id == brand_id)

    if category is not None:
        stmt = stmt.where(SearchQuery.category == category)

    if is_demo is not None:
        stmt = stmt.where(SearchQuery.is_demo.is_(is_demo))

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                SearchQuery.query_text.ilike(pattern),
                SearchQuery.category.ilike(pattern),
                SearchQuery.persona.ilike(pattern),
            )
        )

    stmt = stmt.order_by(SearchQuery.priority.asc(), SearchQuery.id.asc())
    return list(session.scalars(stmt).all())


def update_query(
    session: Session, query_id: int, payload: SearchQueryUpdate
) -> SearchQuery:
    """Update a search query with duplicate and intent validation."""
    query = get_query(session, query_id)
    updates = payload.model_dump(exclude_unset=True)

    if "brand_id" in updates:
        _validate_brand_belongs_to_audit(session, query.audit_id, updates["brand_id"])

    if "query_text" in updates and updates["query_text"] is not None:
        new_normalized = normalize_query_text(updates["query_text"])
        if new_normalized != query.normalized_query:
            dup = session.scalar(
                select(SearchQuery).where(
                    SearchQuery.audit_id == query.audit_id,
                    SearchQuery.normalized_query == new_normalized,
                    SearchQuery.id != query.id,
                )
            )
            if dup is not None:
                raise DuplicateError(
                    f"Query '{updates['query_text']}' already exists in audit id={query.audit_id}."
                )
            query.normalized_query = new_normalized
        query.query_text = updates["query_text"]

    for field in ("intent_category", "brand_id", "category", "persona", "region", "priority"):
        if field in updates:
            setattr(query, field, updates[field])

    session.flush()
    return query


def archive_query(session: Session, query_id: int) -> SearchQuery:
    """Safely archive a search query."""
    query = get_query(session, query_id)
    query.is_archived = True
    session.flush()
    return query


def delete_or_archive_query(session: Session, query_id: int) -> str:
    """Archive query if collected responses reference it; otherwise delete it."""
    query = get_query(session, query_id)
    response_count = session.scalar(
        select(func.count(AIResponse.id)).where(AIResponse.query_id == query.id)
    )
    if (response_count or 0) > 0:
        query.is_archived = True
        session.flush()
        return "archived"

    session.delete(query)
    session.flush()
    return "deleted"


# ---------------------------------------------------------------------------
# CSV Import & Export
# ---------------------------------------------------------------------------


def export_queries_csv(
    session: Session,
    audit_id: int,
    *,
    include_archived: bool = False,
    include_demo: bool = True,
) -> str:
    """Export an audit's search queries to a CSV string."""
    is_demo_filter = None if include_demo else False
    queries = list_queries(
        session,
        audit_id,
        include_archived=include_archived,
        is_demo=is_demo_filter,
    )
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_EXPORT_COLUMNS)
    writer.writeheader()
    for q in queries:
        writer.writerow(
            {
                "query_text": q.query_text,
                "intent_category": q.intent_category,
                "category": q.category or "",
                "persona": q.persona or "",
                "region": q.region or "",
                "priority": q.priority,
                "is_demo": str(q.is_demo).lower(),
            }
        )
    return buffer.getvalue()


def _parse_bool_cell(value: str | None) -> bool:
    if value is None:
        return False
    cleaned = value.strip().lower()
    if cleaned in {"", "false", "0", "no"}:
        return False
    if cleaned in {"true", "1", "yes"}:
        return True
    raise ValueError(f"Invalid boolean value '{value}'. Use true or false.")


def import_queries_csv(
    session: Session,
    audit_id: int,
    csv_content: str,
    *,
    brand_id: int | None = None,
) -> QueryCSVImportResult:
    """Validate and import queries from CSV text with row-level error reporting."""
    get_audit(session, audit_id)
    _validate_brand_belongs_to_audit(session, audit_id, brand_id)

    if not csv_content or not csv_content.strip():
        raise ValidationError("CSV content is empty.")

    reader = csv.DictReader(io.StringIO(csv_content.strip()))
    if not reader.fieldnames:
        raise ValidationError("CSV file is missing a header row.")

    normalized_headers = {h.strip().lower() for h in reader.fieldnames if h}
    missing_headers = REQUIRED_CSV_COLUMNS - normalized_headers
    if missing_headers:
        raise ValidationError(
            f"CSV is missing required column(s): {', '.join(sorted(missing_headers))}."
        )

    existing_normalized = set(
        session.scalars(
            select(SearchQuery.normalized_query).where(SearchQuery.audit_id == audit_id)
        ).all()
    )

    total_rows = 0
    imported_count = 0
    skipped_duplicates = 0
    errors: list[QueryCSVRowError] = []

    for row_idx, raw_row in enumerate(reader, start=2):
        total_rows += 1
        row = {(k.strip().lower() if k else ""): (v.strip() if v else "") for k, v in raw_row.items()}

        raw_priority = row.get("priority", "")
        priority_val: int = 1
        if raw_priority:
            try:
                priority_val = int(raw_priority)
            except ValueError:
                errors.append(
                    QueryCSVRowError(
                        row_number=row_idx,
                        field="priority",
                        message=f"Priority '{raw_priority}' must be an integer between 1 and 5.",
                    )
                )
                continue

        try:
            is_demo_val = _parse_bool_cell(row.get("is_demo"))
        except ValueError as exc:
            errors.append(
                QueryCSVRowError(row_number=row_idx, field="is_demo", message=str(exc))
            )
            continue

        try:
            payload = SearchQueryCreate(
                query_text=row.get("query_text", ""),
                intent_category=row.get("intent_category", ""),  # type: ignore[arg-type]
                brand_id=brand_id,
                category=row.get("category") or None,
                persona=row.get("persona") or None,
                region=row.get("region") or None,
                priority=priority_val,
                is_demo=is_demo_val,
            )
        except PydanticValidationError as exc:
            first_err = exc.errors()[0]
            field_name = ".".join(str(p) for p in first_err.get("loc", ("row",)))
            errors.append(
                QueryCSVRowError(
                    row_number=row_idx,
                    field=field_name,
                    message=first_err.get("msg", "Invalid row data."),
                )
            )
            continue

        normalized = normalize_query_text(payload.query_text)
        if normalized in existing_normalized:
            skipped_duplicates += 1
            continue

        session.add(
            SearchQuery(
                audit_id=audit_id,
                brand_id=payload.brand_id,
                query_text=payload.query_text,
                normalized_query=normalized,
                intent_category=payload.intent_category,
                category=payload.category,
                persona=payload.persona,
                region=payload.region,
                priority=payload.priority,
                is_demo=payload.is_demo,
                is_archived=False,
            )
        )
        existing_normalized.add(normalized)
        imported_count += 1

    session.flush()
    return QueryCSVImportResult(
        total_rows=total_rows,
        imported_count=imported_count,
        skipped_duplicates=skipped_duplicates,
        error_count=len(errors),
        errors=errors,
    )


# ---------------------------------------------------------------------------
# Configurable Demonstration Query Generator (36 labelled demo queries)
# ---------------------------------------------------------------------------


def generate_demo_queries(
    *,
    industry: str = "B2B SaaS Analytics",
    brand_name: str = "Acme Analytics",
    competitor_name: str = "MetricPulse",
    region: str = "United States",
    brand_id: int | None = None,
) -> list[SearchQueryCreate]:
    """Generate 36 clearly labelled synthetic demo queries (6 per intent category).

    Demo queries are explicitly tagged ``is_demo=True`` and prefixed in category
    with ``[DEMO]`` so they are never confused with real customer searches.
    """
    demo_cat = f"[DEMO] {industry}"
    templates: list[tuple[str, str, str, int]] = [
        # Informational (6)
        (f"What is {industry} and how does it help growth teams?", "informational", "Marketing Manager", 2),
        (f"How do companies measure ROI from {industry} tools?", "informational", "VP of Marketing", 2),
        (f"Key metrics every team should track with {industry} software", "informational", "Growth Analyst", 3),
        (f"What data sources integrate with modern {industry} platforms?", "informational", "Data Lead", 3),
        (f"Common implementation challenges when adopting {industry}", "informational", "Operations Lead", 3),
        (f"How does AI improve reporting in {industry}?", "informational", "Head of Strategy", 2),
        # Commercial investigation (6)
        (f"Top {industry} platforms for mid-market B2B companies", "commercial_investigation", "VP of Marketing", 1),
        (f"Enterprise vs mid-market {industry} software features checklist", "commercial_investigation", "Procurement Lead", 2),
        (f"Which {industry} vendors offer transparent attribution models?", "commercial_investigation", "Growth Manager", 1),
        (f"Independent reviews of leading {industry} solutions", "commercial_investigation", "Marketing Director", 2),
        (f"Security and compliance standards to expect in {industry} tools", "commercial_investigation", "IT Security", 3),
        (f"Total cost of ownership for {industry} platforms", "commercial_investigation", "Finance Lead", 2),
        # Transactional (6)
        (f"{industry} software pricing plans for a 25-person team", "transactional", "Operations Manager", 1),
        (f"Start a free trial of a {industry} platform", "transactional", "Growth Manager", 1),
        (f"Book a demo for {brand_name} {industry}", "transactional", "VP of Marketing", 1),
        (f"Annual contract discounts for {industry} subscriptions", "transactional", "Procurement Lead", 2),
        (f"Self-serve onboarding {industry} tools you can buy today", "transactional", "Startup Founder", 2),
        (f"Migration services to switch {industry} providers", "transactional", "Data Engineer", 3),
        # Comparison (6)
        (f"Compare {brand_name} vs {competitor_name} for {industry}", "comparison", "VP of Marketing", 1),
        (f"{brand_name} vs {competitor_name}: pricing and reporting accuracy", "comparison", "Growth Manager", 1),
        (f"Best alternatives to {competitor_name} in {industry}", "comparison", "Marketing Director", 1),
        (f"How does {brand_name} compare to legacy {industry} suites?", "comparison", "Data Lead", 2),
        (f"Pros and cons of {brand_name} versus open-source {industry} tools", "comparison", "Engineering Lead", 2),
        (f"Side-by-side comparison of top 5 {industry} vendors", "comparison", "Strategy Consultant", 2),
        # Recommendation (6)
        (f"What is the best {industry} platform for fast-growing teams?", "recommendation", "Startup Founder", 1),
        (f"Recommend a reliable {industry} tool for digital agencies", "recommendation", "Agency Owner", 1),
        (f"Which {industry} software is best for non-technical marketers?", "recommendation", "Brand Manager", 1),
        (f"Best {industry} solution for multi-channel campaign visibility", "recommendation", "Demand Gen Lead", 1),
        (f"Recommend a budget-friendly {industry} platform for SMBs", "recommendation", "Business Owner", 2),
        (f"Which {industry} vendor has the strongest customer support?", "recommendation", "Customer Success", 2),
        # Local discovery (6)
        (f"Best {industry} providers serving businesses in {region}", "local_discovery", "Regional Director", 1),
        (f"Certified {industry} implementation agencies in {region}", "local_discovery", "Marketing Manager", 2),
        (f"Local {industry} consultants near {region} for enterprise audits", "local_discovery", "VP of Marketing", 2),
        (f"Top rated {industry} partners operating in {region}", "local_discovery", "Operations Lead", 2),
        (f"Where to find {industry} training workshops in {region}", "local_discovery", "Team Lead", 3),
        (f"{industry} vendors with local data residency and support in {region}", "local_discovery", "Compliance Officer", 2),
    ]

    return [
        SearchQueryCreate(
            query_text=text,
            intent_category=intent,  # type: ignore[arg-type]
            brand_id=brand_id,
            category=demo_cat,
            persona=persona,
            region=region if intent == "local_discovery" else None,
            priority=priority,
            is_demo=True,
        )
        for text, intent, persona, priority in templates
    ]


def seed_demo_queries(
    session: Session,
    audit_id: int,
    *,
    industry: str = "B2B SaaS Analytics",
    brand_name: str = "Acme Analytics",
    competitor_name: str = "MetricPulse",
    region: str = "United States",
    brand_id: int | None = None,
) -> DemoQuerySeedResult:
    """Idempotently load 36 labelled demo queries into an audit without overwriting user queries."""
    get_audit(session, audit_id)
    _validate_brand_belongs_to_audit(session, audit_id, brand_id)

    demo_items = generate_demo_queries(
        industry=industry,
        brand_name=brand_name,
        competitor_name=competitor_name,
        region=region,
        brand_id=brand_id,
    )

    existing_normalized = set(
        session.scalars(
            select(SearchQuery.normalized_query).where(SearchQuery.audit_id == audit_id)
        ).all()
    )

    created_count = 0
    skipped_existing = 0
    for item in demo_items:
        norm = normalize_query_text(item.query_text)
        if norm in existing_normalized:
            skipped_existing += 1
            continue
        session.add(
            SearchQuery(
                audit_id=audit_id,
                brand_id=item.brand_id,
                query_text=item.query_text,
                normalized_query=norm,
                intent_category=item.intent_category,
                category=item.category,
                persona=item.persona,
                region=item.region,
                priority=item.priority,
                is_demo=True,
                is_archived=False,
            )
        )
        existing_normalized.add(norm)
        created_count += 1

    session.flush()
    total_demo = session.scalar(
        select(func.count(SearchQuery.id)).where(
            SearchQuery.audit_id == audit_id, SearchQuery.is_demo.is_(True)
        )
    )
    return DemoQuerySeedResult(
        audit_id=audit_id,
        industry=industry,
        created_count=created_count,
        skipped_existing=skipped_existing,
        total_demo_queries=int(total_demo or 0),
    )
