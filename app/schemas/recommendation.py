"""Pydantic v2 schemas for GEO/AEO Recommendations and Pagination."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import normalize_whitespace

PriorityLiteral = Literal["high", "medium", "low"]
EvidenceStrengthLiteral = Literal["strong", "moderate", "limited", "preliminary"]
RecommendationStatusLiteral = Literal[
    "open", "accepted", "in_progress", "completed", "dismissed"
]

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """Consistent pagination envelope for list API endpoints."""

    items: list[T]
    total: int
    limit: int
    offset: int
    has_more: bool


class RecommendationCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=255)
    issue_summary: str = Field(..., min_length=5, max_length=2000)
    recommended_action: str = Field(..., min_length=5, max_length=2000)
    business_relevance: str = Field(..., min_length=5, max_length=2000)
    target_metric: str = Field(..., min_length=2, max_length=64)
    priority: PriorityLiteral = Field(default="medium")
    evidence_strength: EvidenceStrengthLiteral = Field(default="preliminary")
    evidence_json: dict[str, Any] = Field(default_factory=dict)
    brand_id: int | None = Field(default=None)
    review_notes: str | None = Field(default=None, max_length=2000)

    @field_validator("priority", mode="before")
    @classmethod
    def _normalize_priority(cls, v: Any) -> Any:
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("evidence_strength", mode="before")
    @classmethod
    def _normalize_strength(cls, v: Any) -> Any:
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("title", "issue_summary", "recommended_action", "business_relevance", "target_metric")
    @classmethod
    def _clean_text(cls, v: str) -> str:
        cleaned = normalize_whitespace(v)
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


class RecommendationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=255)
    issue_summary: str | None = Field(default=None, min_length=5, max_length=2000)
    recommended_action: str | None = Field(default=None, min_length=5, max_length=2000)
    business_relevance: str | None = Field(default=None, min_length=5, max_length=2000)
    target_metric: str | None = Field(default=None, min_length=2, max_length=64)
    priority: PriorityLiteral | None = Field(default=None)
    evidence_strength: EvidenceStrengthLiteral | None = Field(default=None)
    evidence_json: dict[str, Any] | None = Field(default=None)
    status: RecommendationStatusLiteral | None = Field(default=None)
    review_notes: str | None = Field(default=None, max_length=2000)

    @field_validator("priority", "evidence_strength", "status", mode="before")
    @classmethod
    def _normalize_enum(cls, v: Any) -> Any:
        return v.strip().lower() if isinstance(v, str) else v


class RecommendationDismiss(BaseModel):
    review_notes: str | None = Field(default=None, max_length=2000)


class RecommendationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    audit_id: int
    brand_id: int | None
    title: str
    issue_summary: str
    recommended_action: str
    business_relevance: str
    target_metric: str
    priority: str
    evidence_strength: str
    evidence_json: dict[str, Any]
    status: str
    review_notes: str | None
    created_at: datetime
    updated_at: datetime
