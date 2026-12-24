"""Pydantic v2 schemas for AI Response ingestion, CSV import, and Brand Detection."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ProvenanceLiteral = Literal["manual", "api", "synthetic_demo"]
MentionTypeLiteral = Literal[
    "mention",
    "explicit_recommendation",
    "comparison",
    "negative_or_cautionary",
]
DetectionMethodLiteral = Literal["rule_based", "human_reviewed", "model_assisted"]
SentimentLiteral = Literal["positive", "neutral", "negative", "mixed"]


class AIResponseCreate(BaseModel):
    query_id: int
    platform_id: int
    response_text: str = Field(..., min_length=1)
    provenance: ProvenanceLiteral = Field(default="manual")
    model_name: str | None = Field(default=None, max_length=120)
    collected_at: datetime | None = Field(default=None)
    geography: str | None = Field(default=None, max_length=120)
    collection_method: str = Field(default="manual_entry", min_length=1, max_length=40)
    source_file: str | None = Field(default=None, max_length=255)
    source_metadata: dict[str, Any] = Field(default_factory=dict)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("response_text")
    @classmethod
    def _ensure_non_blank_preserving_original(cls, v: str) -> str:
        # Preserve original response text verbatim; reject only blank/whitespace-only text.
        if not v or not v.strip():
            raise ValueError("Response text cannot be empty or whitespace-only.")
        return v

    @field_validator("model_name", "geography", "source_file", "notes")
    @classmethod
    def _clean_optional(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class AIResponseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    audit_id: int
    query_id: int
    platform_id: int
    model_name: str | None
    response_text: str
    response_hash: str
    provenance: str
    collection_method: str
    collected_at: datetime
    geography: str | None
    source_file: str | None
    source_metadata_json: dict[str, Any]
    notes: str | None
    created_at: datetime
    updated_at: datetime


class ResponseCSVRowError(BaseModel):
    row_number: int
    field: str
    reason: str


class ResponseCSVImportResult(BaseModel):
    total_rows: int
    accepted_rows: int
    rejected_rows: int
    duplicate_rows: int
    errors: list[ResponseCSVRowError] = Field(default_factory=list)


class BrandMentionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    response_id: int
    brand_id: int | None
    competitor_id: int | None
    entity_type: str
    matched_text: str
    matched_alias: str | None
    mention_type: str
    detection_method: str
    sentiment: str | None
    position_index: int | None
    snippet: str | None
    confidence: float
    needs_review: bool
    reviewed_by_human: bool
    review_notes: str | None
    created_at: datetime
    updated_at: datetime


class BrandMentionReview(BaseModel):
    mention_type: MentionTypeLiteral
    sentiment: SentimentLiteral | None = Field(default=None)
    review_notes: str | None = Field(default=None, max_length=2000)


class DetectionRunSummary(BaseModel):
    audit_id: int
    responses_processed: int
    mentions_created: int
    mentions_flagged_for_review: int
    human_reviewed_preserved: int
