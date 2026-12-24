"""Service-layer business logic for AI response collection (manual entry & CSV import)."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utc_now
from app.models import AIPlatform, AIResponse, SearchQuery, compute_response_hash
from app.models.enums import PROVENANCE_VALUES
from app.schemas.common import normalize_query_text
from app.schemas.response import (
    AIResponseCreate,
    ResponseCSVImportResult,
    ResponseCSVRowError,
)
from app.services.audit_service import get_audit
from app.services.exceptions import DuplicateError, NotFoundError, ValidationError

RESPONSE_CSV_TEMPLATE_COLUMNS = [
    "query_text",
    "platform",
    "model_name",
    "response_text",
    "collected_at",
    "geography",
    "provenance",
    "collection_method",
    "source_file",
    "notes",
]

REQUIRED_RESPONSE_CSV_COLUMNS = {"platform", "response_text", "provenance"}


def list_platforms(session: Session, *, active_only: bool = True) -> list[AIPlatform]:
    """List registered AI platforms."""
    stmt = select(AIPlatform)
    if active_only:
        stmt = stmt.where(AIPlatform.is_active.is_(True))
    stmt = stmt.order_by(AIPlatform.name.asc())
    return list(session.scalars(stmt).all())


def get_platform(session: Session, platform_id: int) -> AIPlatform:
    """Fetch a platform by ID or raise NotFoundError."""
    platform = session.get(AIPlatform, platform_id)
    if platform is None:
        raise NotFoundError(f"AIPlatform with id={platform_id} not found.")
    return platform


def _resolve_platform_by_label(session: Session, label: str) -> AIPlatform | None:
    cleaned = label.strip().lower()
    if not cleaned:
        return None
    platforms = session.scalars(select(AIPlatform)).all()
    for p in platforms:
        if p.slug.lower() == cleaned or p.name.lower() == cleaned:
            return p
    return None


def create_response(
    session: Session, audit_id: int, payload: AIResponseCreate
) -> AIResponse:
    """Store a manually entered (or validated) AI response preserving original text.

    Duplicate policy:
    A response is treated as a duplicate when ``(audit_id, query_id, platform_id, response_hash)``
    already exists, where ``response_hash`` is the SHA-256 of whitespace-normalized response text.
    """
    get_audit(session, audit_id)

    query = session.get(SearchQuery, payload.query_id)
    if query is None or query.audit_id != audit_id:
        raise ValidationError(
            f"SearchQuery id={payload.query_id} does not belong to audit id={audit_id}."
        )

    get_platform(session, payload.platform_id)

    response_hash = compute_response_hash(payload.response_text)
    existing = session.scalar(
        select(AIResponse).where(
            AIResponse.audit_id == audit_id,
            AIResponse.query_id == payload.query_id,
            AIResponse.platform_id == payload.platform_id,
            AIResponse.response_hash == response_hash,
        )
    )
    if existing is not None:
        raise DuplicateError(
            "Duplicate AI response detected for the same audit, query, platform, and response text."
        )

    collected_at = payload.collected_at or utc_now()
    if collected_at.tzinfo is None:
        collected_at = collected_at.replace(tzinfo=timezone.utc)

    record = AIResponse(
        audit_id=audit_id,
        query_id=payload.query_id,
        platform_id=payload.platform_id,
        model_name=payload.model_name,
        response_text=payload.response_text,
        response_hash=response_hash,
        provenance=payload.provenance,
        collection_method=payload.collection_method,
        collected_at=collected_at,
        geography=payload.geography,
        source_file=payload.source_file,
        source_metadata_json=payload.source_metadata,
        notes=payload.notes,
    )
    session.add(record)
    session.flush()
    return record


def get_response(session: Session, response_id: int) -> AIResponse:
    """Fetch an AI response by ID or raise NotFoundError."""
    record = session.get(AIResponse, response_id)
    if record is None:
        raise NotFoundError(f"AIResponse with id={response_id} not found.")
    return record


def list_responses(
    session: Session,
    audit_id: int,
    *,
    query_id: int | None = None,
    platform_id: int | None = None,
    provenance: str | None = None,
) -> list[AIResponse]:
    """List collected AI responses for an audit with optional filters."""
    get_audit(session, audit_id)
    stmt = select(AIResponse).where(AIResponse.audit_id == audit_id)

    if query_id is not None:
        stmt = stmt.where(AIResponse.query_id == query_id)
    if platform_id is not None:
        stmt = stmt.where(AIResponse.platform_id == platform_id)
    if provenance is not None:
        if provenance not in PROVENANCE_VALUES:
            raise ValidationError(
                f"Invalid provenance '{provenance}'. Must be one of {PROVENANCE_VALUES}."
            )
        stmt = stmt.where(AIResponse.provenance == provenance)

    stmt = stmt.order_by(AIResponse.collected_at.desc(), AIResponse.id.desc())
    return list(session.scalars(stmt).all())


def get_response_csv_template() -> str:
    """Return a downloadable CSV template with documented headers and one example header comment row."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=RESPONSE_CSV_TEMPLATE_COLUMNS)
    writer.writeheader()
    return buffer.getvalue()


def _parse_iso_timestamp(raw_value: str) -> datetime | None:
    cleaned = raw_value.strip()
    if not cleaned:
        return None
    normalized = cleaned.replace("Z", "+00:00")
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def import_responses_csv(
    session: Session,
    audit_id: int,
    csv_content: str,
    *,
    source_file: str | None = None,
) -> ResponseCSVImportResult:
    """Validate and import collected AI responses from CSV with row-level reporting.

    Accepts either ``query_text`` (matched against existing audit queries) or ``query_id``.
    Preserves original ``response_text`` verbatim and skips duplicate responses cleanly.
    """
    get_audit(session, audit_id)

    if not csv_content or not csv_content.strip():
        raise ValidationError("CSV file is empty.")

    reader = csv.DictReader(io.StringIO(csv_content))
    if not reader.fieldnames:
        raise ValidationError("CSV file is missing a header row.")

    headers = {h.strip().lower() for h in reader.fieldnames if h}
    missing = REQUIRED_RESPONSE_CSV_COLUMNS - headers
    if missing:
        raise ValidationError(
            f"CSV is missing required column(s): {', '.join(sorted(missing))}."
        )
    if "query_text" not in headers and "query_id" not in headers:
        raise ValidationError("CSV must include either 'query_text' or 'query_id'.")

    # Pre-index audit queries and existing response hashes for fast deterministic lookup
    queries = session.scalars(select(SearchQuery).where(SearchQuery.audit_id == audit_id)).all()
    query_by_id = {q.id: q for q in queries}
    query_by_norm = {q.normalized_query: q for q in queries}

    existing_keys = set(
        session.execute(
            select(
                AIResponse.query_id,
                AIResponse.platform_id,
                AIResponse.response_hash,
            ).where(AIResponse.audit_id == audit_id)
        ).all()
    )

    total_rows = 0
    accepted_rows = 0
    rejected_rows = 0
    duplicate_rows = 0
    errors: list[ResponseCSVRowError] = []

    for row_idx, raw_row in enumerate(reader, start=2):
        # Skip completely empty trailing lines
        if not any((v or "").strip() for v in raw_row.values()):
            continue
        total_rows += 1

        # Preserve response_text verbatim; strip only metadata fields
        row_raw = {(k.strip().lower() if k else ""): (v if v is not None else "") for k, v in raw_row.items()}

        # 1. Resolve query
        resolved_query: SearchQuery | None = None
        raw_qid = row_raw.get("query_id", "").strip()
        raw_qtext = row_raw.get("query_text", "").strip()
        if raw_qid:
            try:
                resolved_query = query_by_id.get(int(raw_qid))
            except ValueError:
                rejected_rows += 1
                errors.append(
                    ResponseCSVRowError(
                        row_number=row_idx,
                        field="query_id",
                        reason=f"Invalid query_id '{raw_qid}'. Must be an integer.",
                    )
                )
                continue
        elif raw_qtext:
            resolved_query = query_by_norm.get(normalize_query_text(raw_qtext))

        if resolved_query is None:
            rejected_rows += 1
            errors.append(
                ResponseCSVRowError(
                    row_number=row_idx,
                    field="query_text" if raw_qtext or not raw_qid else "query_id",
                    reason="Query not found in this audit. Add the query to the audit first.",
                )
            )
            continue

        # 2. Resolve platform
        platform_label = row_raw.get("platform", "").strip()
        platform = _resolve_platform_by_label(session, platform_label)
        if platform is None:
            rejected_rows += 1
            errors.append(
                ResponseCSVRowError(
                    row_number=row_idx,
                    field="platform",
                    reason=f"Unknown AI platform '{platform_label}'.",
                )
            )
            continue

        # 3. Parse optional collected_at timestamp
        raw_ts = row_raw.get("collected_at", "").strip()
        try:
            collected_at = _parse_iso_timestamp(raw_ts)
        except ValueError:
            rejected_rows += 1
            errors.append(
                ResponseCSVRowError(
                    row_number=row_idx,
                    field="collected_at",
                    reason=f"Invalid ISO-8601 timestamp '{raw_ts}'.",
                )
            )
            continue

        # 4. Parse optional JSON metadata if present
        raw_meta = row_raw.get("source_metadata", "").strip()
        source_metadata: dict = {}
        if raw_meta:
            try:
                parsed_meta = json.loads(raw_meta)
                if not isinstance(parsed_meta, dict):
                    raise ValueError("must be a JSON object")
                source_metadata = parsed_meta
            except ValueError:
                rejected_rows += 1
                errors.append(
                    ResponseCSVRowError(
                        row_number=row_idx,
                        field="source_metadata",
                        reason="source_metadata must be a valid JSON object.",
                    )
                )
                continue

        # 5. Validate full row via shared Pydantic schema (preserves response_text)
        raw_response_text = row_raw.get("response_text", "")
        raw_provenance = row_raw.get("provenance", "").strip().lower()
        raw_method = row_raw.get("collection_method", "").strip() or "csv_import"
        row_source_file = row_raw.get("source_file", "").strip() or source_file

        try:
            payload = AIResponseCreate(
                query_id=resolved_query.id,
                platform_id=platform.id,
                response_text=raw_response_text,
                provenance=raw_provenance,  # type: ignore[arg-type]
                model_name=row_raw.get("model_name") or None,
                collected_at=collected_at,
                geography=row_raw.get("geography") or None,
                collection_method=raw_method,
                source_file=row_source_file,
                source_metadata=source_metadata,
                notes=row_raw.get("notes") or None,
            )
        except PydanticValidationError as exc:
            first_err = exc.errors()[0]
            field_name = ".".join(str(p) for p in first_err.get("loc", ("row",)))
            rejected_rows += 1
            errors.append(
                ResponseCSVRowError(
                    row_number=row_idx,
                    field=field_name,
                    reason=first_err.get("msg", "Invalid response row."),
                )
            )
            continue

        # 6. Duplicate detection policy
        r_hash = compute_response_hash(payload.response_text)
        dedup_key = (resolved_query.id, platform.id, r_hash)
        if dedup_key in existing_keys:
            duplicate_rows += 1
            errors.append(
                ResponseCSVRowError(
                    row_number=row_idx,
                    field="response_text",
                    reason="Duplicate response skipped (same query, platform, and response text).",
                )
            )
            continue

        record = AIResponse(
            audit_id=audit_id,
            query_id=payload.query_id,
            platform_id=payload.platform_id,
            model_name=payload.model_name,
            response_text=payload.response_text,
            response_hash=r_hash,
            provenance=payload.provenance,
            collection_method=payload.collection_method,
            collected_at=payload.collected_at or utc_now(),
            geography=payload.geography,
            source_file=payload.source_file,
            source_metadata_json=payload.source_metadata,
            notes=payload.notes,
        )
        session.add(record)
        existing_keys.add(dedup_key)
        accepted_rows += 1

    session.flush()
    return ResponseCSVImportResult(
        total_rows=total_rows,
        accepted_rows=accepted_rows,
        rejected_rows=rejected_rows,
        duplicate_rows=duplicate_rows,
        errors=errors,
    )
