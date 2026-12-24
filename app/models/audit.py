"""Audit, Brand, and Competitor ORM models."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import AUDIT_STATUSES, sql_in_clause

if TYPE_CHECKING:
    from app.models.analytics import Recommendation, VisibilityMetric
    from app.models.query import SearchQuery
    from app.models.response import AIResponse, BrandMention


class Audit(TimestampMixin, Base):
    """Top-level visibility audit project."""

    __tablename__ = "audits"
    __table_args__ = (
        CheckConstraint(sql_in_clause("status", AUDIT_STATUSES), name="audit_status"),
        Index("ix_audits_status_is_demo", "status", "is_demo"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    audit_period: Mapped[str | None] = mapped_column(String(80), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    brands: Mapped[list["Brand"]] = relationship(
        back_populates="audit", cascade="all, delete-orphan", passive_deletes=True
    )
    competitors: Mapped[list["Competitor"]] = relationship(
        back_populates="audit", cascade="all, delete-orphan", passive_deletes=True
    )
    search_queries: Mapped[list["SearchQuery"]] = relationship(
        back_populates="audit", cascade="all, delete-orphan", passive_deletes=True
    )
    ai_responses: Mapped[list["AIResponse"]] = relationship(
        back_populates="audit", cascade="all, delete-orphan", passive_deletes=True
    )
    visibility_metrics: Mapped[list["VisibilityMetric"]] = relationship(
        back_populates="audit", cascade="all, delete-orphan", passive_deletes=True
    )
    recommendations: Mapped[list["Recommendation"]] = relationship(
        back_populates="audit", cascade="all, delete-orphan", passive_deletes=True
    )


class Brand(TimestampMixin, Base):
    """Target brand tracked within an audit."""

    __tablename__ = "brands"
    __table_args__ = (
        UniqueConstraint("audit_id", "canonical_name", name="uq_brands_audit_canonical"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    audit_id: Mapped[int] = mapped_column(
        ForeignKey("audits.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    canonical_name: Mapped[str] = mapped_column(String(200), nullable=False)
    aliases_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    website_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    domain: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    industry: Mapped[str | None] = mapped_column(String(120), nullable=True)
    category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    geography: Mapped[str | None] = mapped_column(String(120), nullable=True)
    target_audience: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_target: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)

    audit: Mapped["Audit"] = relationship(back_populates="brands")
    mentions: Mapped[list["BrandMention"]] = relationship(
        back_populates="brand", cascade="all, delete-orphan", passive_deletes=True
    )
    visibility_metrics: Mapped[list["VisibilityMetric"]] = relationship(
        back_populates="brand", cascade="all, delete-orphan", passive_deletes=True
    )
    recommendations: Mapped[list["Recommendation"]] = relationship(
        back_populates="brand", cascade="all, delete-orphan", passive_deletes=True
    )


class Competitor(TimestampMixin, Base):
    """Competitor brand benchmarked within an audit."""

    __tablename__ = "competitors"
    __table_args__ = (
        UniqueConstraint("audit_id", "canonical_name", name="uq_competitors_audit_canonical"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    audit_id: Mapped[int] = mapped_column(
        ForeignKey("audits.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    canonical_name: Mapped[str] = mapped_column(String(200), nullable=False)
    aliases_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    website_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    domain: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)

    audit: Mapped["Audit"] = relationship(back_populates="competitors")
    mentions: Mapped[list["BrandMention"]] = relationship(
        back_populates="competitor", cascade="all, delete-orphan", passive_deletes=True
    )
    visibility_metrics: Mapped[list["VisibilityMetric"]] = relationship(
        back_populates="competitor", cascade="all, delete-orphan", passive_deletes=True
    )
