"""SearchQuery and AIPlatform ORM models."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import INTENT_CATEGORIES, sql_in_clause

if TYPE_CHECKING:
    from app.models.analytics import VisibilityMetric
    from app.models.audit import Audit, Brand
    from app.models.response import AIResponse


class SearchQuery(TimestampMixin, Base):
    """Customer-intent search query evaluated in an audit."""

    __tablename__ = "search_queries"
    __table_args__ = (
        UniqueConstraint("audit_id", "normalized_query", name="uq_queries_audit_normalized"),
        CheckConstraint(sql_in_clause("intent_category", INTENT_CATEGORIES), name="intent_category"),
        CheckConstraint("priority >= 1 AND priority <= 5", name="priority_range"),
        Index("ix_search_queries_audit_intent", "audit_id", "intent_category"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    audit_id: Mapped[int] = mapped_column(
        ForeignKey("audits.id", ondelete="CASCADE"), nullable=False, index=True
    )
    brand_id: Mapped[int | None] = mapped_column(
        ForeignKey("brands.id", ondelete="SET NULL"), nullable=True, index=True
    )
    query_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_query: Mapped[str] = mapped_column(String(500), nullable=False)
    intent_category: Mapped[str] = mapped_column(String(40), nullable=False)
    category: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    persona: Mapped[str | None] = mapped_column(String(120), nullable=True)
    region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)

    audit: Mapped["Audit"] = relationship(back_populates="search_queries")
    brand: Mapped["Brand | None"] = relationship()
    ai_responses: Mapped[list["AIResponse"]] = relationship(
        back_populates="query", cascade="all, delete-orphan", passive_deletes=True
    )


class AIPlatform(TimestampMixin, Base):
    """Registry of AI answer platforms/providers."""

    __tablename__ = "ai_platforms"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    provider: Mapped[str] = mapped_column(String(120), nullable=False)
    default_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    website_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    ai_responses: Mapped[list["AIResponse"]] = relationship(back_populates="platform")
    visibility_metrics: Mapped[list["VisibilityMetric"]] = relationship(back_populates="platform")
