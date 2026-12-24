"""Pydantic v2 schemas for Visibility Metrics, Competitor Intelligence, and Citations."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.query import IntentCategoryLiteral
from app.schemas.response import ProvenanceLiteral


class AnalyticsFilter(BaseModel):
    """Shared filter criteria across metrics, competitor, and citation engines."""

    platform_id: int | None = None
    intent_category: IntentCategoryLiteral | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    provenance: ProvenanceLiteral | None = None


class MetricValueResult(BaseModel):
    """Transparent representation of a single computed metric."""

    metric_name: str
    entity_type: Literal["brand", "competitor", "audit"]
    entity_id: int | None = None
    entity_name: str | None = None
    value: float
    numerator: float
    denominator: float
    unit: str
    counting_unit: str
    sample_size: int
    is_defined: bool
    provenance_scope: str
    caveats: list[str] = Field(default_factory=list)


class AuditVisibilitySummary(BaseModel):
    """Complete visibility metrics report for an audit and filter slice."""

    audit_id: int
    sample_size: int
    distinct_queries_in_scope: int
    provenance_scope: str
    brand_mention_rate: MetricValueResult | None = None
    brand_recommendation_rate: MetricValueResult | None = None
    competitor_mention_rates: list[MetricValueResult] = Field(default_factory=list)
    share_of_ai_voice: list[MetricValueResult] = Field(default_factory=list)
    query_coverage: MetricValueResult | None = None
    citation_frequency: MetricValueResult
    caveats: list[str] = Field(default_factory=list)


class EntityBenchmarkRow(BaseModel):
    entity_type: Literal["brand", "competitor"]
    entity_id: int
    entity_name: str
    mention_responses: int
    mention_rate: float
    recommendation_responses: int
    recommendation_rate: float
    share_of_ai_voice: float
    sample_size: int


class QueryPresenceRow(BaseModel):
    query_id: int
    query_text: str
    intent_category: str
    response_count: int
    target_brand_present: bool
    target_brand_recommended: bool
    competitors_present: list[str] = Field(default_factory=list)
    competitors_recommended: list[str] = Field(default_factory=list)
    entity_presence: dict[str, bool] = Field(default_factory=dict)


class SliceComparisonRow(BaseModel):
    slice_key: str
    slice_label: str
    sample_size: int
    entity_mention_rates: dict[str, float] = Field(default_factory=dict)
    entity_recommendation_rates: dict[str, float] = Field(default_factory=dict)


class VisibilityGapRow(BaseModel):
    query_id: int
    query_text: str
    intent_category: str
    response_count: int
    competitors_present: list[str]
    platforms: list[str]


class CompetitorIntelligenceReport(BaseModel):
    audit_id: int
    sample_size: int
    provenance_scope: str
    target_brand_name: str | None = None
    benchmarks: list[EntityBenchmarkRow] = Field(default_factory=list)
    query_presence_matrix: list[QueryPresenceRow] = Field(default_factory=list)
    platform_comparison: list[SliceComparisonRow] = Field(default_factory=list)
    intent_comparison: list[SliceComparisonRow] = Field(default_factory=list)
    visibility_gaps: list[VisibilityGapRow] = Field(default_factory=list)
    comparability_warnings: list[str] = Field(default_factory=list)


class CitationExtractionSummary(BaseModel):
    audit_id: int
    responses_processed: int
    citations_extracted: int
    duplicate_urls_skipped: int
    malformed_urls_ignored: int


class URLCitationStat(BaseModel):
    normalized_url: str
    domain: str
    citation_count: int
    distinct_responses: int
    source_type_inferred: str


class DomainCitationStat(BaseModel):
    domain: str
    total_citations: int
    distinct_responses: int
    citation_share_pct: float
    source_type_inferred: str
    associated_entities: list[str] = Field(default_factory=list)


class SliceCitationStat(BaseModel):
    slice_key: str
    slice_label: str
    response_count: int
    citation_count: int
    citations_per_response: float
    top_domains: list[str] = Field(default_factory=list)


class CitationIntelligenceReport(BaseModel):
    audit_id: int
    sample_size: int
    responses_with_citations: int
    total_citations: int
    citations_per_response: float
    provenance_scope: str
    by_url: list[URLCitationStat] = Field(default_factory=list)
    by_domain: list[DomainCitationStat] = Field(default_factory=list)
    by_platform: list[SliceCitationStat] = Field(default_factory=list)
    by_intent: list[SliceCitationStat] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
