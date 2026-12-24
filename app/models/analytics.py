"""VisibilityMetric and Recommendation ORM models."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, utc_now
from app.models.enums import (
    EVIDENCE_STRENGTH_VALUES,
    INTENT_CATEGORIES,
    METRIC_NAMES,
    PRIORITY_VALUES,
    PROVENANCE_SCOPES,
    RECOMMENDATION_STATUSES,
    sql_in_clause,
)

if TYPE_CHECKING:
    from app.models.audit import Audit, Brand, Competitor
    from app.models.query import AIPlatform


class VisibilityMetric(TimestampMixin, Base):
    """Persisted audit visibility metric snapshot with explicit sample size and provenance."""

    __tablename__ = "visibility_metrics"
    __table_args__ = (
        CheckConstraint(sql_in_clause("metric_name", METRIC_NAMES), name="metric_name"),
        CheckConstraint(
            sql_in_clause("intent_category", INTENT_CATEGORIES, allow_null=True),
            name="metric_intent_category",
        ),
        CheckConstraint(
            sql_in_clause("provenance_scope", PROVENANCE_SCOPES), name="provenance_scope"
        ),
        CheckConstraint("denominator >= 0", name="denominator_non_negative"),
        CheckConstraint("sample_size >= 0", name="sample_size_non_negative"),
        CheckConstraint(
            "NOT (brand_id IS NOT NULL AND competitor_id IS NOT NULL)",
            name="single_entity",
        ),
        Index(
            "ix_visibility_metrics_audit_metric_platform",
            "audit_id",
            "metric_name",
            "platform_id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    audit_id: Mapped[int] = mapped_column(
        ForeignKey("audits.id", ondelete="CASCADE"), nullable=False, index=True
    )
    brand_id: Mapped[int | None] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), nullable=True, index=True
    )
    competitor_id: Mapped[int | None] = mapped_column(
        ForeignKey("competitors.id", ondelete="CASCADE"), nullable=True, index=True
    )
    platform_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_platforms.id", ondelete="SET NULL"), nullable=True, index=True
    )
    intent_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    metric_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    metric_value: Mapped[float] = mapped_column(Float, nullable=False)
    numerator: Mapped[float] = mapped_column(Float, nullable=False)
    denominator: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False, default="percentage")
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False)
    provenance_scope: Mapped[str] = mapped_column(String(32), nullable=False, default="all")
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    audit: Mapped["Audit"] = relationship(back_populates="visibility_metrics")
    brand: Mapped["Brand | None"] = relationship(back_populates="visibility_metrics")
    competitor: Mapped["Competitor | None"] = relationship(back_populates="visibility_metrics")
    platform: Mapped["AIPlatform | None"] = relationship(back_populates="visibility_metrics")


class Recommendation(TimestampMixin, Base):
    """Evidence-linked, reviewable GEO/AEO recommendation."""

    __tablename__ = "recommendations"
    __table_args__ = (
        CheckConstraint(sql_in_clause("priority", PRIORITY_VALUES), name="priority"),
        CheckConstraint(
            sql_in_clause("evidence_strength", EVIDENCE_STRENGTH_VALUES),
            name="evidence_strength",
        ),
        CheckConstraint(
            sql_in_clause("status", RECOMMENDATION_STATUSES),
            name="recommendation_status",
        ),
        Index("ix_recommendations_audit_priority_status", "audit_id", "priority", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    audit_id: Mapped[int] = mapped_column(
        ForeignKey("audits.id", ondelete="CASCADE"), nullable=False, index=True
    )
    brand_id: Mapped[int | None] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    issue_summary: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    business_relevance: Mapped[str] = mapped_column(Text, nullable=False)
    target_metric: Mapped[str] = mapped_column(String(64), nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    evidence_strength: Mapped[str] = mapped_column(String(20), nullable=False)
    evidence_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open", index=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    audit: Mapped["Audit"] = relationship(back_populates="recommendations")
    brand: Mapped["Brand | None"] = relationship(back_populates="recommendations")
