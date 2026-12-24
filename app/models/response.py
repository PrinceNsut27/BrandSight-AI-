"""AIResponse, BrandMention, and Citation ORM models."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, utc_now
from app.models.enums import (
    DETECTION_METHODS,
    ENTITY_TYPES,
    MENTION_TYPES,
    PROVENANCE_VALUES,
    SENTIMENT_VALUES,
    sql_in_clause,
)

if TYPE_CHECKING:
    from app.models.audit import Audit, Brand, Competitor
    from app.models.query import AIPlatform, SearchQuery


def compute_response_hash(response_text: str) -> str:
    """Compute a deterministic SHA-256 hash of normalized response text."""
    normalized = " ".join(response_text.strip().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class AIResponse(TimestampMixin, Base):
    """Collected AI-generated answer for a search query on a specific platform."""

    __tablename__ = "ai_responses"
    __table_args__ = (
        UniqueConstraint(
            "audit_id",
            "query_id",
            "platform_id",
            "response_hash",
            name="uq_ai_responses_dedup",
        ),
        CheckConstraint(sql_in_clause("provenance", PROVENANCE_VALUES), name="provenance"),
        Index("ix_ai_responses_audit_provenance", "audit_id", "provenance"),
        Index("ix_ai_responses_audit_platform", "audit_id", "platform_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    audit_id: Mapped[int] = mapped_column(
        ForeignKey("audits.id", ondelete="CASCADE"), nullable=False, index=True
    )
    query_id: Mapped[int] = mapped_column(
        ForeignKey("search_queries.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform_id: Mapped[int] = mapped_column(
        ForeignKey("ai_platforms.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    model_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    response_text: Mapped[str] = mapped_column(Text, nullable=False)
    response_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    provenance: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    collection_method: Mapped[str] = mapped_column(
        String(40), nullable=False, default="manual_entry"
    )
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    geography: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_file: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    audit: Mapped["Audit"] = relationship(back_populates="ai_responses")
    query: Mapped["SearchQuery"] = relationship(back_populates="ai_responses")
    platform: Mapped["AIPlatform"] = relationship(back_populates="ai_responses")
    brand_mentions: Mapped[list["BrandMention"]] = relationship(
        back_populates="response", cascade="all, delete-orphan", passive_deletes=True
    )
    citations: Mapped[list["Citation"]] = relationship(
        back_populates="response", cascade="all, delete-orphan", passive_deletes=True
    )


class BrandMention(TimestampMixin, Base):
    """Detected target-brand or competitor mention within an AI response."""

    __tablename__ = "brand_mentions"
    __table_args__ = (
        CheckConstraint(sql_in_clause("entity_type", ENTITY_TYPES), name="entity_type"),
        CheckConstraint(sql_in_clause("mention_type", MENTION_TYPES), name="mention_type"),
        CheckConstraint(
            sql_in_clause("detection_method", DETECTION_METHODS), name="detection_method"
        ),
        CheckConstraint(
            sql_in_clause("sentiment", SENTIMENT_VALUES, allow_null=True), name="sentiment"
        ),
        CheckConstraint(
            "position_index IS NULL OR position_index >= 0", name="position_non_negative"
        ),
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="confidence_range"),
        CheckConstraint(
            "(entity_type = 'brand' AND brand_id IS NOT NULL AND competitor_id IS NULL) OR "
            "(entity_type = 'competitor' AND competitor_id IS NOT NULL AND brand_id IS NULL)",
            name="entity_xor",
        ),
        Index("ix_brand_mentions_response_entity_type", "response_id", "entity_type", "mention_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    response_id: Mapped[int] = mapped_column(
        ForeignKey("ai_responses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    brand_id: Mapped[int | None] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), nullable=True, index=True
    )
    competitor_id: Mapped[int | None] = mapped_column(
        ForeignKey("competitors.id", ondelete="CASCADE"), nullable=True, index=True
    )
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    matched_text: Mapped[str] = mapped_column(String(255), nullable=False)
    matched_alias: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mention_type: Mapped[str] = mapped_column(String(32), nullable=False)
    detection_method: Mapped[str] = mapped_column(
        String(40), nullable=False, default="rule_based"
    )
    sentiment: Mapped[str | None] = mapped_column(String(20), nullable=True)
    position_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    reviewed_by_human: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    response: Mapped["AIResponse"] = relationship(back_populates="brand_mentions")
    brand: Mapped["Brand | None"] = relationship(back_populates="mentions")
    competitor: Mapped["Competitor | None"] = relationship(back_populates="mentions")


class Citation(TimestampMixin, Base):
    """URL and normalized domain extracted strictly from a collected AI response."""

    __tablename__ = "citations"
    __table_args__ = (
        UniqueConstraint("response_id", "normalized_url", name="uq_citations_response_url"),
        CheckConstraint(
            "position_index IS NULL OR position_index >= 0", name="citation_position_non_negative"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    response_id: Mapped[int] = mapped_column(
        ForeignKey("ai_responses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    raw_url: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_url: Mapped[str] = mapped_column(Text, nullable=False)
    domain: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    source_title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    position_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_valid_url: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    response: Mapped["AIResponse"] = relationship(back_populates="citations")
