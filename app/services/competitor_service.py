"""Competitor Intelligence & Query-Level Visibility Gap Engine."""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AIResponse, Brand, Competitor
from app.schemas.analytics import (
    AnalyticsFilter,
    CompetitorIntelligenceReport,
    EntityBenchmarkRow,
    QueryPresenceRow,
    SliceComparisonRow,
    VisibilityGapRow,
)
from app.services.analytics_helpers import (
    build_sample_caveats,
    determine_provenance_scope,
    load_filtered_responses,
)
from app.services.audit_service import MIN_COMPETITORS_PER_AUDIT


def _pct(num: int, den: int) -> float:
    return round((num / den) * 100.0, 2) if den > 0 else 0.0


def _compute_slice_rates(
    slice_responses: list[AIResponse],
    target_brand: Brand | None,
    competitors: list[Competitor],
) -> tuple[dict[str, float], dict[str, float]]:
    n = len(slice_responses)
    mention_sets: dict[str, set[int]] = {}
    rec_sets: dict[str, set[int]] = {}

    if target_brand is not None:
        mention_sets[target_brand.name] = set()
        rec_sets[target_brand.name] = set()
    for comp in competitors:
        mention_sets[comp.name] = set()
        rec_sets[comp.name] = set()

    comp_by_id = {c.id: c.name for c in competitors}
    for resp in slice_responses:
        for m in resp.brand_mentions:
            if target_brand is not None and m.brand_id == target_brand.id:
                mention_sets[target_brand.name].add(resp.id)
                if m.mention_type == "explicit_recommendation":
                    rec_sets[target_brand.name].add(resp.id)
            elif m.competitor_id is not None and m.competitor_id in comp_by_id:
                cname = comp_by_id[m.competitor_id]
                mention_sets[cname].add(resp.id)
                if m.mention_type == "explicit_recommendation":
                    rec_sets[cname].add(resp.id)

    mention_rates = {name: _pct(len(ids), n) for name, ids in mention_sets.items()}
    rec_rates = {name: _pct(len(ids), n) for name, ids in rec_sets.items()}
    return mention_rates, rec_rates


def analyze_competitors(
    session: Session,
    audit_id: int,
    filters: AnalyticsFilter | None = None,
) -> CompetitorIntelligenceReport:
    """Build competitor benchmarking, presence matrix, platform/intent slices, and gap queries."""
    flt = filters or AnalyticsFilter()
    responses = load_filtered_responses(session, audit_id, flt)
    provenance_scope = determine_provenance_scope(responses, flt.provenance)
    warnings = build_sample_caveats(responses, provenance_scope)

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

    if len(competitors) < MIN_COMPETITORS_PER_AUDIT:
        warnings.append(
            f"Only {len(competitors)} active competitor(s) configured (recommended 2–5 for balanced benchmarking)."
        )

    methods = {r.collection_method for r in responses}
    if len(methods) > 1:
        warnings.append(
            f"Multiple collection methods present ({', '.join(sorted(methods))}); compare slices with caution."
        )

    n_responses = len(responses)
    comp_by_id = {c.id: c for c in competitors}

    # Entity-level response sets
    brand_mentions: set[int] = set()
    brand_recs: set[int] = set()
    comp_mentions: dict[int, set[int]] = {c.id: set() for c in competitors}
    comp_recs: dict[int, set[int]] = {c.id: set() for c in competitors}

    by_query: dict[int, list[AIResponse]] = defaultdict(list)
    by_platform: dict[tuple[str, str], list[AIResponse]] = defaultdict(list)
    by_intent: dict[str, list[AIResponse]] = defaultdict(list)

    for resp in responses:
        by_query[resp.query_id].append(resp)
        p_key = (
            str(resp.platform_id),
            resp.platform.name if resp.platform else f"Platform {resp.platform_id}",
        )
        by_platform[p_key].append(resp)
        if resp.query:
            by_intent[resp.query.intent_category].append(resp)

        for m in resp.brand_mentions:
            if target_brand is not None and m.brand_id == target_brand.id:
                brand_mentions.add(resp.id)
                if m.mention_type == "explicit_recommendation":
                    brand_recs.add(resp.id)
            elif m.competitor_id is not None and m.competitor_id in comp_mentions:
                comp_mentions[m.competitor_id].add(resp.id)
                if m.mention_type == "explicit_recommendation":
                    comp_recs[m.competitor_id].add(resp.id)

    # Check platform coverage comparability
    if len(by_platform) > 1:
        platform_counts = [len(rs) for rs in by_platform.values()]
        if min(platform_counts) != max(platform_counts):
            warnings.append(
                f"Uneven platform sample sizes (min={min(platform_counts)}, max={max(platform_counts)}); "
                "cross-platform rates may not be directly comparable."
            )
        platform_query_sets = [{r.query_id for r in rs} for rs in by_platform.values()]
        if any(qs != platform_query_sets[0] for qs in platform_query_sets[1:]):
            warnings.append(
                "Platforms cover different query subsets; inspect query-level presence before comparing totals."
            )

    # 1. Benchmarks (target brand + competitors)
    total_entity_appearances = (len(brand_mentions) if target_brand else 0) + sum(
        len(s) for s in comp_mentions.values()
    )
    benchmarks: list[EntityBenchmarkRow] = []
    if target_brand is not None:
        benchmarks.append(
            EntityBenchmarkRow(
                entity_type="brand",
                entity_id=target_brand.id,
                entity_name=target_brand.name,
                mention_responses=len(brand_mentions),
                mention_rate=_pct(len(brand_mentions), n_responses),
                recommendation_responses=len(brand_recs),
                recommendation_rate=_pct(len(brand_recs), n_responses),
                share_of_ai_voice=_pct(len(brand_mentions), total_entity_appearances),
                sample_size=n_responses,
            )
        )
    for comp in competitors:
        cm = len(comp_mentions[comp.id])
        cr = len(comp_recs[comp.id])
        benchmarks.append(
            EntityBenchmarkRow(
                entity_type="competitor",
                entity_id=comp.id,
                entity_name=comp.name,
                mention_responses=cm,
                mention_rate=_pct(cm, n_responses),
                recommendation_responses=cr,
                recommendation_rate=_pct(cr, n_responses),
                share_of_ai_voice=_pct(cm, total_entity_appearances),
                sample_size=n_responses,
            )
        )

    # 2. Query-level brand presence matrix & 3. Visibility gaps
    presence_matrix: list[QueryPresenceRow] = []
    visibility_gaps: list[VisibilityGapRow] = []

    for qid in sorted(by_query.keys()):
        q_resps = by_query[qid]
        query_obj = q_resps[0].query
        q_text = query_obj.query_text if query_obj else f"Query {qid}"
        q_intent = query_obj.intent_category if query_obj else "unknown"

        t_present = False
        t_rec = False
        c_present: set[str] = set()
        c_rec: set[str] = set()
        platforms_in_q: set[str] = set()

        for resp in q_resps:
            if resp.platform:
                platforms_in_q.add(resp.platform.name)
            for m in resp.brand_mentions:
                if target_brand is not None and m.brand_id == target_brand.id:
                    t_present = True
                    if m.mention_type == "explicit_recommendation":
                        t_rec = True
                elif m.competitor_id is not None and m.competitor_id in comp_by_id:
                    cname = comp_by_id[m.competitor_id].name
                    c_present.add(cname)
                    if m.mention_type == "explicit_recommendation":
                        c_rec.add(cname)

        entity_presence: dict[str, bool] = {}
        if target_brand is not None:
            entity_presence[target_brand.name] = t_present
        for comp in competitors:
            entity_presence[comp.name] = comp.name in c_present

        presence_matrix.append(
            QueryPresenceRow(
                query_id=qid,
                query_text=q_text,
                intent_category=q_intent,
                response_count=len(q_resps),
                target_brand_present=t_present,
                target_brand_recommended=t_rec,
                competitors_present=sorted(c_present),
                competitors_recommended=sorted(c_rec),
                entity_presence=entity_presence,
            )
        )

        if (not t_present) and c_present:
            visibility_gaps.append(
                VisibilityGapRow(
                    query_id=qid,
                    query_text=q_text,
                    intent_category=q_intent,
                    response_count=len(q_resps),
                    competitors_present=sorted(c_present),
                    platforms=sorted(platforms_in_q),
                )
            )

    # 4. Platform-wise comparison
    platform_comparison: list[SliceComparisonRow] = []
    for (p_id_str, p_name), p_resps in sorted(by_platform.items(), key=lambda x: x[0][1]):
        m_rates, r_rates = _compute_slice_rates(p_resps, target_brand, competitors)
        platform_comparison.append(
            SliceComparisonRow(
                slice_key=p_id_str,
                slice_label=p_name,
                sample_size=len(p_resps),
                entity_mention_rates=m_rates,
                entity_recommendation_rates=r_rates,
            )
        )

    # 5. Intent-wise comparison
    intent_comparison: list[SliceComparisonRow] = []
    for intent_key, i_resps in sorted(by_intent.items()):
        m_rates, r_rates = _compute_slice_rates(i_resps, target_brand, competitors)
        intent_comparison.append(
            SliceComparisonRow(
                slice_key=intent_key,
                slice_label=intent_key,
                sample_size=len(i_resps),
                entity_mention_rates=m_rates,
                entity_recommendation_rates=r_rates,
            )
        )

    return CompetitorIntelligenceReport(
        audit_id=audit_id,
        sample_size=n_responses,
        provenance_scope=provenance_scope,
        target_brand_name=target_brand.name if target_brand else None,
        benchmarks=benchmarks,
        query_presence_matrix=presence_matrix,
        platform_comparison=platform_comparison,
        intent_comparison=intent_comparison,
        visibility_gaps=visibility_gaps,
        comparability_warnings=warnings,
    )
