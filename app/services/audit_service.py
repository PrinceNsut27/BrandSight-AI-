"""Service-layer business logic for Audits, Brands, and Competitors."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Audit, Brand, BrandMention, Competitor, VisibilityMetric
from app.models.enums import AUDIT_STATUSES
from app.schemas.audit import (
    AuditCreate,
    AuditUpdate,
    BrandCreate,
    BrandUpdate,
    CompetitorCreate,
    CompetitorReadiness,
    CompetitorUpdate,
)
from app.schemas.common import extract_domain, normalize_canonical_name
from app.services.exceptions import (
    BusinessRuleError,
    DuplicateError,
    NotFoundError,
    ValidationError,
)

MIN_COMPETITORS_PER_AUDIT = 2
MAX_COMPETITORS_PER_AUDIT = 5


# ---------------------------------------------------------------------------
# Audit Management
# ---------------------------------------------------------------------------


def create_audit(session: Session, payload: AuditCreate) -> Audit:
    """Create a new audit."""
    audit = Audit(
        name=payload.name,
        description=payload.description,
        status=payload.status,
        audit_period=payload.audit_period,
        is_demo=payload.is_demo,
        notes=payload.notes,
    )
    session.add(audit)
    session.flush()
    return audit


def get_audit(session: Session, audit_id: int) -> Audit:
    """Fetch an audit by ID or raise NotFoundError."""
    audit = session.get(Audit, audit_id)
    if audit is None:
        raise NotFoundError(f"Audit with id={audit_id} not found.")
    return audit


def list_audits(
    session: Session,
    *,
    include_archived: bool = False,
    status: str | None = None,
    is_demo: bool | None = None,
) -> list[Audit]:
    """List audits with optional status, demo, and archive filters."""
    stmt = select(Audit)
    if status is not None:
        if status not in AUDIT_STATUSES:
            raise ValidationError(
                f"Invalid audit status '{status}'. Must be one of {AUDIT_STATUSES}."
            )
        stmt = stmt.where(Audit.status == status)
    elif not include_archived:
        stmt = stmt.where(Audit.status != "archived")

    if is_demo is not None:
        stmt = stmt.where(Audit.is_demo.is_(is_demo))

    stmt = stmt.order_by(Audit.created_at.desc(), Audit.id.desc())
    return list(session.scalars(stmt).all())


def update_audit(session: Session, audit_id: int, payload: AuditUpdate) -> Audit:
    """Update editable fields of an audit."""
    audit = get_audit(session, audit_id)
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(audit, field, value)
    session.flush()
    return audit


def archive_audit(session: Session, audit_id: int) -> Audit:
    """Safely archive an audit without deleting or orphaning related records."""
    audit = get_audit(session, audit_id)
    audit.status = "archived"
    session.flush()
    return audit


# ---------------------------------------------------------------------------
# Brand Management
# ---------------------------------------------------------------------------


def create_brand(session: Session, audit_id: int, payload: BrandCreate) -> Brand:
    """Create a target brand within an audit."""
    get_audit(session, audit_id)
    canonical = normalize_canonical_name(payload.name)

    existing_brand = session.scalar(
        select(Brand).where(Brand.audit_id == audit_id, Brand.canonical_name == canonical)
    )
    if existing_brand is not None:
        raise DuplicateError(
            f"Brand '{payload.name}' already exists in audit id={audit_id}."
        )

    conflicting_comp = session.scalar(
        select(Competitor).where(
            Competitor.audit_id == audit_id,
            Competitor.canonical_name == canonical,
            Competitor.is_archived.is_(False),
        )
    )
    if conflicting_comp is not None:
        raise DuplicateError(
            f"'{payload.name}' is already registered as a competitor in audit id={audit_id}."
        )

    brand = Brand(
        audit_id=audit_id,
        name=payload.name,
        canonical_name=canonical,
        aliases_json=payload.aliases,
        website_url=payload.website_url,
        domain=extract_domain(payload.website_url),
        industry=payload.industry,
        category=payload.category,
        geography=payload.geography,
        target_audience=payload.target_audience,
        description=payload.description,
        is_target=True,
        is_archived=False,
    )
    session.add(brand)
    session.flush()
    return brand


def get_brand(session: Session, brand_id: int) -> Brand:
    """Fetch a brand by ID or raise NotFoundError."""
    brand = session.get(Brand, brand_id)
    if brand is None:
        raise NotFoundError(f"Brand with id={brand_id} not found.")
    return brand


def list_brands(
    session: Session, audit_id: int, *, include_archived: bool = False
) -> list[Brand]:
    """List brands belonging to an audit."""
    get_audit(session, audit_id)
    stmt = select(Brand).where(Brand.audit_id == audit_id)
    if not include_archived:
        stmt = stmt.where(Brand.is_archived.is_(False))
    stmt = stmt.order_by(Brand.id.asc())
    return list(session.scalars(stmt).all())


def update_brand(session: Session, brand_id: int, payload: BrandUpdate) -> Brand:
    """Update a brand's metadata, validating duplicates and URLs."""
    brand = get_brand(session, brand_id)
    updates = payload.model_dump(exclude_unset=True)

    if "name" in updates and updates["name"] is not None:
        new_canonical = normalize_canonical_name(updates["name"])
        if new_canonical != brand.canonical_name:
            dup = session.scalar(
                select(Brand).where(
                    Brand.audit_id == brand.audit_id,
                    Brand.canonical_name == new_canonical,
                    Brand.id != brand.id,
                )
            )
            if dup is not None:
                raise DuplicateError(
                    f"Brand '{updates['name']}' already exists in audit id={brand.audit_id}."
                )
            brand.canonical_name = new_canonical
        brand.name = updates["name"]

    if "aliases" in updates and updates["aliases"] is not None:
        brand.aliases_json = updates["aliases"]

    if "website_url" in updates and updates["website_url"] is not None:
        brand.website_url = updates["website_url"]
        brand.domain = extract_domain(updates["website_url"])

    for field in ("industry", "category", "geography", "target_audience", "description"):
        if field in updates:
            setattr(brand, field, updates[field])

    session.flush()
    return brand


def archive_brand(session: Session, brand_id: int) -> Brand:
    """Safely archive a brand without deleting historical mentions or metrics."""
    brand = get_brand(session, brand_id)
    brand.is_archived = True
    session.flush()
    return brand


# ---------------------------------------------------------------------------
# Competitor Management (2 to 5 active competitors per audit)
# ---------------------------------------------------------------------------


def _count_active_competitors(session: Session, audit_id: int) -> int:
    count = session.scalar(
        select(func.count(Competitor.id)).where(
            Competitor.audit_id == audit_id, Competitor.is_archived.is_(False)
        )
    )
    return int(count or 0)


def create_competitor(
    session: Session, audit_id: int, payload: CompetitorCreate
) -> Competitor:
    """Add a competitor to an audit (enforcing max 5 active competitors and no duplicates)."""
    get_audit(session, audit_id)
    active_count = _count_active_competitors(session, audit_id)
    if active_count >= MAX_COMPETITORS_PER_AUDIT:
        raise BusinessRuleError(
            f"Audit id={audit_id} already has the maximum of {MAX_COMPETITORS_PER_AUDIT} "
            "active competitors. Archive or remove one before adding another."
        )

    canonical = normalize_canonical_name(payload.name)

    existing_comp = session.scalar(
        select(Competitor).where(
            Competitor.audit_id == audit_id, Competitor.canonical_name == canonical
        )
    )
    if existing_comp is not None:
        raise DuplicateError(
            f"Competitor '{payload.name}' already exists in audit id={audit_id}."
        )

    conflicting_brand = session.scalar(
        select(Brand).where(
            Brand.audit_id == audit_id,
            Brand.canonical_name == canonical,
            Brand.is_archived.is_(False),
        )
    )
    if conflicting_brand is not None:
        raise DuplicateError(
            f"'{payload.name}' is already the target brand in audit id={audit_id}."
        )

    competitor = Competitor(
        audit_id=audit_id,
        name=payload.name,
        canonical_name=canonical,
        aliases_json=payload.aliases,
        website_url=payload.website_url,
        domain=extract_domain(payload.website_url),
        category=payload.category,
        description=payload.description,
        notes=payload.notes,
        is_archived=False,
    )
    session.add(competitor)
    session.flush()
    return competitor


def get_competitor(session: Session, competitor_id: int) -> Competitor:
    """Fetch a competitor by ID or raise NotFoundError."""
    competitor = session.get(Competitor, competitor_id)
    if competitor is None:
        raise NotFoundError(f"Competitor with id={competitor_id} not found.")
    return competitor


def list_competitors(
    session: Session, audit_id: int, *, include_archived: bool = False
) -> list[Competitor]:
    """List competitors for an audit."""
    get_audit(session, audit_id)
    stmt = select(Competitor).where(Competitor.audit_id == audit_id)
    if not include_archived:
        stmt = stmt.where(Competitor.is_archived.is_(False))
    stmt = stmt.order_by(Competitor.id.asc())
    return list(session.scalars(stmt).all())


def update_competitor(
    session: Session, competitor_id: int, payload: CompetitorUpdate
) -> Competitor:
    """Update a competitor's metadata with duplicate and URL validation."""
    competitor = get_competitor(session, competitor_id)
    updates = payload.model_dump(exclude_unset=True)

    if "name" in updates and updates["name"] is not None:
        new_canonical = normalize_canonical_name(updates["name"])
        if new_canonical != competitor.canonical_name:
            dup = session.scalar(
                select(Competitor).where(
                    Competitor.audit_id == competitor.audit_id,
                    Competitor.canonical_name == new_canonical,
                    Competitor.id != competitor.id,
                )
            )
            if dup is not None:
                raise DuplicateError(
                    f"Competitor '{updates['name']}' already exists in audit id={competitor.audit_id}."
                )
            competitor.canonical_name = new_canonical
        competitor.name = updates["name"]

    if "aliases" in updates and updates["aliases"] is not None:
        competitor.aliases_json = updates["aliases"]

    if "website_url" in updates:
        competitor.website_url = updates["website_url"]
        competitor.domain = extract_domain(updates["website_url"])

    for field in ("category", "description", "notes"):
        if field in updates:
            setattr(competitor, field, updates[field])

    session.flush()
    return competitor


def archive_competitor(session: Session, competitor_id: int) -> Competitor:
    """Safely archive a competitor."""
    competitor = get_competitor(session, competitor_id)
    competitor.is_archived = True
    session.flush()
    return competitor


def remove_competitor(session: Session, competitor_id: int) -> str:
    """Remove a competitor safely: archive if referenced by mentions/metrics, else delete."""
    competitor = get_competitor(session, competitor_id)
    has_mentions = session.scalar(
        select(func.count(BrandMention.id)).where(BrandMention.competitor_id == competitor.id)
    )
    has_metrics = session.scalar(
        select(func.count(VisibilityMetric.id)).where(
            VisibilityMetric.competitor_id == competitor.id
        )
    )
    if (has_mentions or 0) > 0 or (has_metrics or 0) > 0:
        competitor.is_archived = True
        session.flush()
        return "archived"

    session.delete(competitor)
    session.flush()
    return "deleted"


def check_competitor_readiness(session: Session, audit_id: int) -> CompetitorReadiness:
    """Verify whether an audit has between 2 and 5 active competitors."""
    get_audit(session, audit_id)
    active_count = _count_active_competitors(session, audit_id)
    if active_count < MIN_COMPETITORS_PER_AUDIT:
        return CompetitorReadiness(
            audit_id=audit_id,
            active_count=active_count,
            min_required=MIN_COMPETITORS_PER_AUDIT,
            max_allowed=MAX_COMPETITORS_PER_AUDIT,
            is_ready=False,
            message=(
                f"Audit has {active_count} active competitor(s); add at least "
                f"{MIN_COMPETITORS_PER_AUDIT - active_count} more (minimum {MIN_COMPETITORS_PER_AUDIT})."
            ),
        )
    return CompetitorReadiness(
        audit_id=audit_id,
        active_count=active_count,
        min_required=MIN_COMPETITORS_PER_AUDIT,
        max_allowed=MAX_COMPETITORS_PER_AUDIT,
        is_ready=True,
        message=f"Audit has {active_count} active competitors (within {MIN_COMPETITORS_PER_AUDIT}–{MAX_COMPETITORS_PER_AUDIT}).",
    )
