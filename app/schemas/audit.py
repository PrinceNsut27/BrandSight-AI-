"""Pydantic v2 schemas for Audit, Brand, and Competitor workflows."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import normalize_aliases, normalize_whitespace, validate_http_url

AuditStatusLiteral = Literal["draft", "active", "completed", "archived"]


class AuditCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    status: AuditStatusLiteral = Field(default="active")
    audit_period: str | None = Field(default=None, max_length=80)
    is_demo: bool = Field(default=False)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        cleaned = normalize_whitespace(v)
        if not cleaned:
            raise ValueError("Audit name cannot be blank.")
        return cleaned

    @field_validator("audit_period")
    @classmethod
    def _clean_period(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_whitespace(v)
        return cleaned or None


class AuditUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    status: AuditStatusLiteral | None = Field(default=None)
    audit_period: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_whitespace(v)
        if not cleaned:
            raise ValueError("Audit name cannot be blank.")
        return cleaned


class AuditRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    status: str
    audit_period: str | None
    is_demo: bool
    notes: str | None
    created_at: datetime
    updated_at: datetime


class BrandCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    website_url: str = Field(..., min_length=1, max_length=500)
    aliases: list[str] = Field(default_factory=list)
    industry: str = Field(..., min_length=1, max_length=120)
    category: str = Field(..., min_length=1, max_length=120)
    geography: str | None = Field(default=None, max_length=120)
    target_audience: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name", "industry", "category")
    @classmethod
    def _clean_required(cls, v: str) -> str:
        cleaned = normalize_whitespace(v)
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("website_url")
    @classmethod
    def _validate_url(cls, v: str) -> str:
        validated = validate_http_url(v)
        if not validated:
            raise ValueError("Canonical website URL is required.")
        return validated

    @field_validator("aliases")
    @classmethod
    def _clean_aliases(cls, v: list[str]) -> list[str]:
        return normalize_aliases(v)


class BrandUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    website_url: str | None = Field(default=None, max_length=500)
    aliases: list[str] | None = Field(default=None)
    industry: str | None = Field(default=None, min_length=1, max_length=120)
    category: str | None = Field(default=None, min_length=1, max_length=120)
    geography: str | None = Field(default=None, max_length=120)
    target_audience: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name", "industry", "category")
    @classmethod
    def _clean_optional_text(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_whitespace(v)
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("website_url")
    @classmethod
    def _validate_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        validated = validate_http_url(v)
        if not validated:
            raise ValueError("Canonical website URL cannot be empty.")
        return validated

    @field_validator("aliases")
    @classmethod
    def _clean_aliases(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return normalize_aliases(v)


class BrandRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    audit_id: int
    name: str
    canonical_name: str
    aliases_json: list[str]
    website_url: str | None
    domain: str | None
    industry: str | None
    category: str | None
    geography: str | None
    target_audience: str | None
    description: str | None
    is_target: bool
    is_archived: bool
    created_at: datetime
    updated_at: datetime


class CompetitorCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    website_url: str | None = Field(default=None, max_length=500)
    aliases: list[str] = Field(default_factory=list)
    category: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        cleaned = normalize_whitespace(v)
        if not cleaned:
            raise ValueError("Competitor name cannot be blank.")
        return cleaned

    @field_validator("website_url")
    @classmethod
    def _validate_url(cls, v: str | None) -> str | None:
        return validate_http_url(v)

    @field_validator("aliases")
    @classmethod
    def _clean_aliases(cls, v: list[str]) -> list[str]:
        return normalize_aliases(v)


class CompetitorUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    website_url: str | None = Field(default=None, max_length=500)
    aliases: list[str] | None = Field(default=None)
    category: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_whitespace(v)
        if not cleaned:
            raise ValueError("Competitor name cannot be blank.")
        return cleaned

    @field_validator("website_url")
    @classmethod
    def _validate_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return validate_http_url(v)

    @field_validator("aliases")
    @classmethod
    def _clean_aliases(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return normalize_aliases(v)


class CompetitorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    audit_id: int
    name: str
    canonical_name: str
    aliases_json: list[str]
    website_url: str | None
    domain: str | None
    category: str | None
    description: str | None
    notes: str | None
    is_archived: bool
    created_at: datetime
    updated_at: datetime


class CompetitorReadiness(BaseModel):
    """Validation summary for the 2-to-5 competitors-per-audit rule."""

    audit_id: int
    active_count: int
    min_required: int = 2
    max_allowed: int = 5
    is_ready: bool
    message: str
