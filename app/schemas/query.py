"""Pydantic v2 schemas for Customer-Intent Search Queries and CSV import."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import normalize_whitespace

IntentCategoryLiteral = Literal[
    "informational",
    "commercial_investigation",
    "transactional",
    "comparison",
    "recommendation",
    "local_discovery",
]


class SearchQueryCreate(BaseModel):
    query_text: str = Field(..., min_length=3, max_length=500)
    intent_category: IntentCategoryLiteral
    brand_id: int | None = Field(default=None)
    category: str | None = Field(default=None, max_length=120)
    persona: str | None = Field(default=None, max_length=120)
    region: str | None = Field(default=None, max_length=120)
    priority: int = Field(default=1, ge=1, le=5)
    is_demo: bool = Field(default=False)

    @field_validator("query_text")
    @classmethod
    def _clean_query(cls, v: str) -> str:
        cleaned = normalize_whitespace(v)
        if len(cleaned) < 3:
            raise ValueError("Query text must be at least 3 characters.")
        return cleaned

    @field_validator("category", "persona", "region")
    @classmethod
    def _clean_optional(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_whitespace(v)
        return cleaned or None


class SearchQueryUpdate(BaseModel):
    query_text: str | None = Field(default=None, min_length=3, max_length=500)
    intent_category: IntentCategoryLiteral | None = Field(default=None)
    brand_id: int | None = Field(default=None)
    category: str | None = Field(default=None, max_length=120)
    persona: str | None = Field(default=None, max_length=120)
    region: str | None = Field(default=None, max_length=120)
    priority: int | None = Field(default=None, ge=1, le=5)

    @field_validator("query_text")
    @classmethod
    def _clean_query(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_whitespace(v)
        if len(cleaned) < 3:
            raise ValueError("Query text must be at least 3 characters.")
        return cleaned


class SearchQueryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    audit_id: int
    brand_id: int | None
    query_text: str
    normalized_query: str
    intent_category: str
    category: str | None
    persona: str | None
    region: str | None
    priority: int
    is_demo: bool
    is_archived: bool
    created_at: datetime
    updated_at: datetime


class QueryCSVRowError(BaseModel):
    row_number: int
    field: str
    message: str


class QueryCSVImportResult(BaseModel):
    total_rows: int
    imported_count: int
    skipped_duplicates: int
    error_count: int
    errors: list[QueryCSVRowError] = Field(default_factory=list)


class DemoQuerySeedResult(BaseModel):
    audit_id: int
    industry: str
    created_count: int
    skipped_existing: int
    total_demo_queries: int
