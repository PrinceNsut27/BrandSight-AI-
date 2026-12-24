"""Auditable Visibility Metrics Engine.

All metrics are computed strictly from persisted database records respecting
audit, platform, intent, date, and provenance filters.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utc_now
from app.models import Brand, Competitor, VisibilityMetric
from app.schemas.analytics import (
    AnalyticsFilter,
    AuditVisibilitySummary,
    MetricValueResult,
)
from app.services.analytics_helpers import (
    build_sample_caveats,
    determine_provenance_scope,
    load_filtered_responses,
)


def _safe_pct(numerator: float, denominator: float) -> tuple[float, bool]:
    if denominator <= 0:
        return 0.0, False
    return round((numerator / denominator) * 100.0, 2), True


def _safe_ratio(numerator: float, denominator: float) -> tuple[float, bool]:
    if denominator <= 0:
        return 0.0, False
    return round(numerator / denominator, 4), True


def calculate_visibility_metrics(
    session: Session,
    audit_id: int,
    filters: AnalyticsFilter | None = None,
) -> AuditVisibilitySummary:
    """Compute all 6 documented visibility metrics for an audit and filter slice.

    Counting units:
    - brand_mention_rate, brand_recommendation_rate, competitor_mention_rate:
      distinct responses (deduplicated per response_id + entity) / total filtered responses.
    - share_of_ai_voice:
      distinct response-level appearances of entity / sum of distinct response-level
      appearances across target brand + active competitors.
    - query_coverage:
      distinct queries where target brand appears in >= 1 response / distinct queries
      with >= 1 filtered response.
    - citation_frequency:
      total unique valid (response_id, normalized_url) citations / total filtered responses.
    """
    flt = filters or AnalyticsFilter()
    responses = load_filtered_responses(session, audit_id, flt)
    provenance_scope = determine_provenance_scope(responses, flt.provenance)
    caveats = build_sample_caveats(responses, provenance_scope)

    target_brand = session.scalar(
        select(Brand)
        .where(
            Brand.audit_id == audit_id,
            Brand.is_target.is_(True),
            Brand.is_archived.is_(False),
        )
        .order_by(Brand.id.asc())
    )
    competitors = list(
        session.scalars(
            select(Competitor)
            .where(Competitor.audit_id == audit_id, Competitor.is_archived.is_(False))
            .order_by(Competitor.id.asc())
        ).all()
    )

    n_responses = len(responses)
    distinct_query_ids = {r.query_id for r in responses}
    n_queries = len(distinct_query_ids)

    # Response-level deduplicated sets per entity
    brand_mention_resp_ids: set[int] = set()
    brand_rec_resp_ids: set[int] = set()
    brand_covered_query_ids: set[int] = set()
    comp_mention_resp_ids: dict[int, set[int]] = {c.id: set() for c in competitors}
    total_valid_citations = 0

    for resp in responses:
        total_valid_citations += sum(1 for c in resp.citations if c.is_valid_url)
        for m in resp.brand_mentions:
            if target_brand is not None and m.brand_id == target_brand.id:
                brand_mention_resp_ids.add(resp.id)
                brand_covered_query_ids.add(resp.query_id)
                if m.mention_type == "explicit_recommendation":
                    brand_rec_resp_ids.add(resp.id)
            elif m.competitor_id is not None and m.competitor_id in comp_mention_resp_ids:
                comp_mention_resp_ids[m.competitor_id].add(resp.id)

    # 1 & 2. Brand Mention Rate & Brand Recommendation Rate
    brand_mention_metric: MetricValueResult | None = None
    brand_rec_metric: MetricValueResult | None = None
    query_coverage_metric: MetricValueResult | None = None

    if target_brand is not None:
        bm_val, bm_def = _safe_pct(len(brand_mention_resp_ids), n_responses)
        brand_mention_metric = MetricValueResult(
            metric_name="brand_mention_rate",
            entity_type="brand",
            entity_id=target_brand.id,
            entity_name=target_brand.name,
            value=bm_val,
            numerator=float(len(brand_mention_resp_ids)),
            denominator=float(n_responses),
            unit="percentage",
            counting_unit="responses",
            sample_size=n_responses,
            is_defined=bm_def,
            provenance_scope=provenance_scope,
            caveats=list(caveats),
        )

        br_val, br_def = _safe_pct(len(brand_rec_resp_ids), n_responses)
        brand_rec_metric = MetricValueResult(
            metric_name="brand_recommendation_rate",
            entity_type="brand",
            entity_id=target_brand.id,
            entity_name=target_brand.name,
            value=br_val,
            numerator=float(len(brand_rec_resp_ids)),
            denominator=float(n_responses),
            unit="percentage",
            counting_unit="responses",
            sample_size=n_responses,
            is_defined=br_def,
            provenance_scope=provenance_scope,
            caveats=list(caveats),
        )

        # 5. Query Coverage
        qc_val, qc_def = _safe_pct(len(brand_covered_query_ids), n_queries)
        query_coverage_metric = MetricValueResult(
            metric_name="query_coverage",
            entity_type="brand",
            entity_id=target_brand.id,
            entity_name=target_brand.name,
            value=qc_val,
            numerator=float(len(brand_covered_query_ids)),
            denominator=float(n_queries),
            unit="percentage",
            counting_unit="queries",
            sample_size=n_queries,
            is_defined=qc_def,
            provenance_scope=provenance_scope,
            caveats=list(caveats),
        )
    else:
        caveats.append("No active target brand is configured for this audit.")

    # 3. Competitor Mention Rates
    competitor_mention_metrics: list[MetricValueResult] = []
    for comp in competitors:
        cm_num = len(comp_mention_resp_ids[comp.id])
        cm_val, cm_def = _safe_pct(cm_num, n_responses)
        competitor_mention_metrics.append(
            MetricValueResult(
                metric_name="competitor_mention_rate",
                entity_type="competitor",
                entity_id=comp.id,
                entity_name=comp.name,
                value=cm_val,
                numerator=float(cm_num),
                denominator=float(n_responses),
                unit="percentage",
                counting_unit="responses",
                sample_size=n_responses,
                is_defined=cm_def,
                provenance_scope=provenance_scope,
                caveats=list(caveats),
            )
        )

    # 4. Share of AI Voice (response-level entity appearances across brand + competitors)
    total_entity_appearances = (
        len(brand_mention_resp_ids) if target_brand is not None else 0
    ) + sum(len(s) for s in comp_mention_resp_ids.values())

    sov_metrics: list[MetricValueResult] = []
    if target_brand is not None:
        sov_val, sov_def = _safe_pct(len(brand_mention_resp_ids), total_entity_appearances)
        sov_metrics.append(
            MetricValueResult(
                metric_name="share_of_ai_voice",
                entity_type="brand",
                entity_id=target_brand.id,
                entity_name=target_brand.name,
                value=sov_val,
                numerator=float(len(brand_mention_resp_ids)),
                denominator=float(total_entity_appearances),
                unit="percentage",
                counting_unit="entity_response_appearances",
                sample_size=n_responses,
                is_defined=sov_def,
                provenance_scope=provenance_scope,
                caveats=list(caveats),
            )
        )
    for comp in competitors:
        c_num = len(comp_mention_resp_ids[comp.id])
        sov_val, sov_def = _safe_pct(c_num, total_entity_appearances)
        sov_metrics.append(
            MetricValueResult(
                metric_name="share_of_ai_voice",
                entity_type="competitor",
                entity_id=comp.id,
                entity_name=comp.name,
                value=sov_val,
                numerator=float(c_num),
                denominator=float(total_entity_appearances),
                unit="percentage",
                counting_unit="entity_response_appearances",
                sample_size=n_responses,
                is_defined=sov_def,
                provenance_scope=provenance_scope,
                caveats=list(caveats),
            )
        )

    # 6. Citation Frequency
    cf_val, cf_def = _safe_ratio(total_valid_citations, n_responses)
    citation_freq_metric = MetricValueResult(
        metric_name="citation_frequency",
        entity_type="audit",
        entity_id=None,
        entity_name=None,
        value=cf_val,
        numerator=float(total_valid_citations),
        denominator=float(n_responses),
        unit="citations_per_response",
        counting_unit="unique_response_citations",
        sample_size=n_responses,
        is_defined=cf_def,
        provenance_scope=provenance_scope,
        caveats=list(caveats),
    )

    return AuditVisibilitySummary(
        audit_id=audit_id,
        sample_size=n_responses,
        distinct_queries_in_scope=n_queries,
        provenance_scope=provenance_scope,
        brand_mention_rate=brand_mention_metric,
        brand_recommendation_rate=brand_rec_metric,
        competitor_mention_rates=competitor_mention_metrics,
        share_of_ai_voice=sov_metrics,
        query_coverage=query_coverage_metric,
        citation_frequency=citation_freq_metric,
        caveats=caveats,
    )


def persist_visibility_metrics(
    session: Session,
    audit_id: int,
    filters: AnalyticsFilter | None = None,
) -> list[VisibilityMetric]:
    """Compute and persist a snapshot of all visibility metrics to ``visibility_metrics``."""
    flt = filters or AnalyticsFilter()
    summary = calculate_visibility_metrics(session, audit_id, flt)
    computed_at = utc_now()

    all_results: list[MetricValueResult] = []
    if summary.brand_mention_rate:
        all_results.append(summary.brand_mention_rate)
    if summary.brand_recommendation_rate:
        all_results.append(summary.brand_recommendation_rate)
    all_results.extend(summary.competitor_mention_rates)
    all_results.extend(summary.share_of_ai_voice)
    if summary.query_coverage:
        all_results.append(summary.query_coverage)
    all_results.append(summary.citation_frequency)

    persisted: list[VisibilityMetric] = []
    for item in all_results:
        row = VisibilityMetric(
            audit_id=audit_id,
            brand_id=item.entity_id if item.entity_type == "brand" else None,
            competitor_id=item.entity_id if item.entity_type == "competitor" else None,
            platform_id=flt.platform_id,
            intent_category=flt.intent_category,
            metric_name=item.metric_name,
            metric_value=item.value,
            numerator=item.numerator,
            denominator=item.denominator,
            unit=item.unit,
            sample_size=item.sample_size,
            provenance_scope=item.provenance_scope,
            computed_at=computed_at,
            notes="; ".join(item.caveats) if item.caveats else None,
        )
        session.add(row)
        persisted.append(row)

    session.flush()
    return persisted
