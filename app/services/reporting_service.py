"""CSV and PDF Client Audit Report generation service.

Generates structured CSV exports and multi-page B2B PDF audit reports directly
from persisted audit data via existing analytics services. Never fabricates
missing numbers or citations, and visibly labels all synthetic_demo records.
"""

from __future__ import annotations

import csv
import io
import textwrap
from datetime import datetime, timezone

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.schemas.analytics import (
    AnalyticsFilter,
    AuditVisibilitySummary,
    CitationIntelligenceReport,
    CompetitorIntelligenceReport,
)
from app.schemas.recommendation import RecommendationRead
from app.services import (
    audit_service,
    citation_service,
    competitor_service,
    metrics_service,
    query_service,
    recommendation_service,
)
from app.services.analytics_helpers import load_filtered_responses
from app.services.exceptions import ValidationError

VALID_CSV_REPORT_TYPES = (
    "metrics",
    "competitor_matrix",
    "visibility_gaps",
    "citations",
    "recommendations",
    "queries",
)


class AuditReportPayload(BaseModel):
    """Complete structured payload for client audit reporting (all 8 sections)."""

    generated_at: datetime
    audit_id: int
    audit_name: str
    audit_status: str
    audit_period: str | None = None
    audit_description: str | None = None
    is_demo_audit: bool
    contains_synthetic_demo: bool
    target_brand_name: str | None = None
    target_brand_website: str | None = None
    competitor_names: list[str] = Field(default_factory=list)
    sample_size: int
    provenance_counts: dict[str, int] = Field(default_factory=dict)
    collection_methods: list[str] = Field(default_factory=list)
    platforms_and_models: list[str] = Field(default_factory=list)
    metrics: AuditVisibilitySummary
    competitor_intelligence: CompetitorIntelligenceReport
    citation_intelligence: CitationIntelligenceReport
    recommendations: list[RecommendationRead] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


def _escape_mpl_text(value: str) -> str:
    """Escape dollar signs so matplotlib does not parse prose as LaTeX mathtext."""
    return value.replace("$", r"\$")


def build_audit_report_payload(
    session: Session,
    audit_id: int,
    filters: AnalyticsFilter | None = None,
) -> AuditReportPayload:
    """Assemble all 8 report sections from existing services without duplicating logic."""
    audit = audit_service.get_audit(session, audit_id)
    brands = audit_service.list_brands(session, audit_id, include_archived=False)
    competitors = audit_service.list_competitors(session, audit_id, include_archived=False)
    target_brand = brands[0] if brands else None

    flt = filters or AnalyticsFilter()
    responses = load_filtered_responses(session, audit_id, flt)

    provenance_counts: dict[str, int] = {}
    methods_set: set[str] = set()
    platform_models: set[str] = set()
    for r in responses:
        provenance_counts[r.provenance] = provenance_counts.get(r.provenance, 0) + 1
        methods_set.add(r.collection_method)
        p_name = r.platform.name if r.platform else f"Platform {r.platform_id}"
        m_name = r.model_name or "unspecified model"
        platform_models.add(f"{p_name} ({m_name})")

    metrics_summary = metrics_service.calculate_visibility_metrics(session, audit_id, flt)
    comp_report = competitor_service.analyze_competitors(session, audit_id, flt)
    cit_report = citation_service.analyze_citations(session, audit_id, flt)
    recs = recommendation_service.list_recommendations(
        session, audit_id, include_dismissed=False
    )

    contains_synthetic = bool(audit.is_demo or provenance_counts.get("synthetic_demo", 0) > 0)

    limitations = list(
        dict.fromkeys(
            [
                *metrics_summary.caveats,
                *comp_report.comparability_warnings,
                *cit_report.caveats,
                "BrandSight AI audits collected responses only; results do not guarantee future AI rankings, mentions, or citations.",
                "Observed gaps and recommendations are evidence-linked hypotheses, not proof of causal platform behavior.",
            ]
        )
    )

    return AuditReportPayload(
        generated_at=datetime.now(timezone.utc),
        audit_id=audit.id,
        audit_name=audit.name,
        audit_status=audit.status,
        audit_period=audit.audit_period,
        audit_description=audit.description,
        is_demo_audit=audit.is_demo,
        contains_synthetic_demo=contains_synthetic,
        target_brand_name=target_brand.name if target_brand else None,
        target_brand_website=target_brand.website_url if target_brand else None,
        competitor_names=[c.name for c in competitors],
        sample_size=len(responses),
        provenance_counts=provenance_counts,
        collection_methods=sorted(methods_set),
        platforms_and_models=sorted(platform_models),
        metrics=metrics_summary,
        competitor_intelligence=comp_report,
        citation_intelligence=cit_report,
        recommendations=[RecommendationRead.model_validate(r) for r in recs],
        limitations=limitations,
    )


# ---------------------------------------------------------------------------
# CSV Export Helpers
# ---------------------------------------------------------------------------


def export_metrics_csv(
    session: Session, audit_id: int, filters: AnalyticsFilter | None = None
) -> str:
    """Export computed visibility metrics with numerator, denominator, unit, and provenance."""
    summary = metrics_service.calculate_visibility_metrics(session, audit_id, filters)
    rows = []
    if summary.brand_mention_rate:
        rows.append(summary.brand_mention_rate)
    if summary.brand_recommendation_rate:
        rows.append(summary.brand_recommendation_rate)
    rows.extend(summary.competitor_mention_rates)
    rows.extend(summary.share_of_ai_voice)
    if summary.query_coverage:
        rows.append(summary.query_coverage)
    rows.append(summary.citation_frequency)

    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=[
            "metric_name",
            "entity_type",
            "entity_name",
            "value",
            "numerator",
            "denominator",
            "unit",
            "counting_unit",
            "sample_size",
            "is_defined",
            "provenance_scope",
        ],
    )
    writer.writeheader()
    for m in rows:
        writer.writerow(
            {
                "metric_name": m.metric_name,
                "entity_type": m.entity_type,
                "entity_name": m.entity_name or "Audit Total",
                "value": m.value,
                "numerator": m.numerator,
                "denominator": m.denominator,
                "unit": m.unit,
                "counting_unit": m.counting_unit,
                "sample_size": m.sample_size,
                "is_defined": str(m.is_defined).lower(),
                "provenance_scope": m.provenance_scope,
            }
        )
    return buf.getvalue()


def export_competitor_matrix_csv(
    session: Session, audit_id: int, filters: AnalyticsFilter | None = None
) -> str:
    """Export the query-level brand & competitor presence matrix to CSV."""
    report = competitor_service.analyze_competitors(session, audit_id, filters)
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=[
            "query_id",
            "query_text",
            "intent_category",
            "response_count",
            "target_brand_present",
            "target_brand_recommended",
            "competitors_present",
            "competitors_recommended",
            "provenance_scope",
        ],
    )
    writer.writeheader()
    for row in report.query_presence_matrix:
        writer.writerow(
            {
                "query_id": row.query_id,
                "query_text": row.query_text,
                "intent_category": row.intent_category,
                "response_count": row.response_count,
                "target_brand_present": str(row.target_brand_present).lower(),
                "target_brand_recommended": str(row.target_brand_recommended).lower(),
                "competitors_present": "; ".join(row.competitors_present),
                "competitors_recommended": "; ".join(row.competitors_recommended),
                "provenance_scope": report.provenance_scope,
            }
        )
    return buf.getvalue()


def export_visibility_gaps_csv(
    session: Session, audit_id: int, filters: AnalyticsFilter | None = None
) -> str:
    """Export query-level visibility gaps where competitors appear and target brand is absent."""
    report = competitor_service.analyze_competitors(session, audit_id, filters)
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=[
            "query_id",
            "query_text",
            "intent_category",
            "response_count",
            "competitors_present",
            "platforms",
            "provenance_scope",
        ],
    )
    writer.writeheader()
    for gap in report.visibility_gaps:
        writer.writerow(
            {
                "query_id": gap.query_id,
                "query_text": gap.query_text,
                "intent_category": gap.intent_category,
                "response_count": gap.response_count,
                "competitors_present": "; ".join(gap.competitors_present),
                "platforms": "; ".join(gap.platforms),
                "provenance_scope": report.provenance_scope,
            }
        )
    return buf.getvalue()


def export_citations_csv(
    session: Session, audit_id: int, filters: AnalyticsFilter | None = None
) -> str:
    """Export domain-level citation intelligence to CSV."""
    report = citation_service.analyze_citations(session, audit_id, filters)
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=[
            "domain",
            "total_citations",
            "distinct_responses",
            "citation_share_pct",
            "source_type_inferred",
            "associated_entities",
            "provenance_scope",
        ],
    )
    writer.writeheader()
    for d in report.by_domain:
        writer.writerow(
            {
                "domain": d.domain,
                "total_citations": d.total_citations,
                "distinct_responses": d.distinct_responses,
                "citation_share_pct": d.citation_share_pct,
                "source_type_inferred": d.source_type_inferred,
                "associated_entities": "; ".join(d.associated_entities),
                "provenance_scope": report.provenance_scope,
            }
        )
    return buf.getvalue()


def export_csv_by_type(
    session: Session,
    audit_id: int,
    report_type: str,
    filters: AnalyticsFilter | None = None,
) -> str:
    """Dispatch CSV export by report type with strict validation."""
    key = report_type.strip().lower()
    if key not in VALID_CSV_REPORT_TYPES:
        raise ValidationError(
            f"Unknown CSV report_type '{report_type}'. Must be one of {VALID_CSV_REPORT_TYPES}."
        )
    if key == "metrics":
        return export_metrics_csv(session, audit_id, filters)
    if key == "competitor_matrix":
        return export_competitor_matrix_csv(session, audit_id, filters)
    if key == "visibility_gaps":
        return export_visibility_gaps_csv(session, audit_id, filters)
    if key == "citations":
        return export_citations_csv(session, audit_id, filters)
    if key == "recommendations":
        return recommendation_service.export_recommendations_csv(session, audit_id)
    return query_service.export_queries_csv(session, audit_id)


# ---------------------------------------------------------------------------
# Multi-Page Executive PDF Audit Report Generator
# ---------------------------------------------------------------------------


def _new_page(title: str, subtitle: str, synthetic_banner: bool):
    fig = plt.figure(figsize=(8.5, 11.0), dpi=150)
    ax = fig.add_axes([0.06, 0.05, 0.88, 0.90])
    ax.axis("off")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)

    y = 0.98
    if synthetic_banner:
        ax.add_patch(
            plt.Rectangle((0.0, y - 0.038), 1.0, 0.038, facecolor="#FFF3CD", edgecolor="#D97706", lw=1.0)
        )
        ax.text(
            0.5,
            y - 0.019,
            "SYNTHETIC / DEMO DATA INCLUDED — NOT LIVE AI PLATFORM OBSERVATIONS",
            ha="center",
            va="center",
            fontsize=8.5,
            fontweight="bold",
            color="#92400E",
        )
        y -= 0.055

    ax.text(0.0, y, _escape_mpl_text(title), fontsize=15, fontweight="bold", color="#0F172A", va="top")
    y -= 0.032
    ax.text(0.0, y, _escape_mpl_text(subtitle), fontsize=9, color="#475569", va="top")
    y -= 0.018
    ax.plot([0, 1], [y, y], color="#CBD5E1", lw=1.0)
    y -= 0.025
    return fig, ax, y


def _write_lines(ax, y: float, lines: list[str], *, fontsize: float = 8.8, color: str = "#1E293B", wrap_width: int = 96, line_step: float = 0.019) -> float:
    for line in lines:
        wrapped = textwrap.wrap(line, width=wrap_width) or [""]
        for seg in wrapped:
            if y < 0.06:
                return y
            ax.text(0.0, y, _escape_mpl_text(seg), fontsize=fontsize, color=color, va="top")
            y -= line_step
    return y


def _write_section_heading(ax, y: float, heading: str) -> float:
    if y < 0.09:
        return y
    ax.text(0.0, y, _escape_mpl_text(heading), fontsize=11, fontweight="bold", color="#1D4ED8", va="top")
    return y - 0.024


def generate_audit_pdf_bytes(
    session: Session,
    audit_id: int,
    filters: AnalyticsFilter | None = None,
) -> bytes:
    """Generate a client-ready multi-page PDF audit report for the selected audit."""
    payload = build_audit_report_payload(session, audit_id, filters)
    buffer = io.BytesIO()

    with PdfPages(buffer) as pdf:
        # ---- PAGE 1: Executive Scope, Collection Metadata & Key Metrics ----
        fig, ax, y = _new_page(
            f"BrandSight AI — Audit Report: {payload.audit_name}",
            f"Generated {payload.generated_at.strftime('%Y-%m-%d %H:%M UTC')} | Audit ID: {payload.audit_id} | Status: {payload.audit_status}",
            payload.contains_synthetic_demo,
        )

        y = _write_section_heading(ax, y, "1. Audit Scope & Entities")
        scope_lines = [
            f"Target Brand: {payload.target_brand_name or 'Not configured'} ({payload.target_brand_website or 'No website'})",
            f"Tracked Competitors ({len(payload.competitor_names)}): {', '.join(payload.competitor_names) if payload.competitor_names else 'None configured'}",
            f"Audit Period: {payload.audit_period or 'Not specified'}",
            f"Description: {payload.audit_description or 'No description provided.'}",
        ]
        y = _write_lines(ax, y, scope_lines) - 0.015

        y = _write_section_heading(ax, y, "2. Collection Methods, Platforms & Sample Sizes")
        prov_summary = (
            ", ".join(f"{k}: {v}" for k, v in sorted(payload.provenance_counts.items()))
            if payload.provenance_counts
            else "No collected responses"
        )
        meta_lines = [
            f"Collected Responses in Scope (n): {payload.sample_size} | Distinct Queries: {payload.metrics.distinct_queries_in_scope}",
            f"Provenance Breakdown: {prov_summary}",
            f"Collection Methods: {', '.join(payload.collection_methods) if payload.collection_methods else 'None'}",
            f"Platforms & Models: {', '.join(payload.platforms_and_models) if payload.platforms_and_models else 'None'}",
        ]
        y = _write_lines(ax, y, meta_lines) - 0.015

        y = _write_section_heading(ax, y, "3. Core Visibility Metrics (Observed Sample)")
        m = payload.metrics
        metric_lines: list[str] = []
        if m.brand_mention_rate:
            metric_lines.append(
                f"• Brand Mention Rate ({m.brand_mention_rate.entity_name}): "
                f"{m.brand_mention_rate.value}% ({int(m.brand_mention_rate.numerator)}/{int(m.brand_mention_rate.denominator)} {m.brand_mention_rate.counting_unit})"
                + ("" if m.brand_mention_rate.is_defined else " [undefined: empty sample]")
            )
        if m.brand_recommendation_rate:
            metric_lines.append(
                f"• Brand Recommendation Rate ({m.brand_recommendation_rate.entity_name}): "
                f"{m.brand_recommendation_rate.value}% ({int(m.brand_recommendation_rate.numerator)}/{int(m.brand_recommendation_rate.denominator)} {m.brand_recommendation_rate.counting_unit})"
            )
        if m.query_coverage:
            metric_lines.append(
                f"• Query Coverage: {m.query_coverage.value}% "
                f"({int(m.query_coverage.numerator)}/{int(m.query_coverage.denominator)} {m.query_coverage.counting_unit})"
            )
        metric_lines.append(
            f"• Citation Frequency: {m.citation_frequency.value} citations/response "
            f"({int(m.citation_frequency.numerator)} unique citations / {int(m.citation_frequency.denominator)} responses)"
        )
        if not metric_lines:
            metric_lines.append("No metrics available for this audit.")
        _write_lines(ax, y, metric_lines)
        pdf.savefig(fig)
        plt.close(fig)

        # ---- PAGE 2: Competitor Comparison & Visibility Gaps ----
        fig, ax, y = _new_page(
            "Brand Visibility & Competitor Benchmarking",
            f"Audit: {payload.audit_name} | Sample Size: n={payload.sample_size}",
            payload.contains_synthetic_demo,
        )

        y = _write_section_heading(ax, y, "4. Target Brand vs. Competitor Comparison")
        comp = payload.competitor_intelligence
        if comp.benchmarks:
            bench_lines = [
                f"• [{b.entity_type.upper()}] {b.entity_name}: Mention Rate={b.mention_rate}% "
                f"({b.mention_responses}/{b.sample_size}), Rec Rate={b.recommendation_rate}% "
                f"({b.recommendation_responses}/{b.sample_size}), Share of AI Voice={b.share_of_ai_voice}%"
                for b in comp.benchmarks
            ]
        else:
            bench_lines = ["No target brand or competitor benchmarks available (empty dataset)."]
        y = _write_lines(ax, y, bench_lines) - 0.015

        y = _write_section_heading(ax, y, f"5. Query-Level Visibility Gaps ({len(comp.visibility_gaps)} found)")
        if comp.visibility_gaps:
            gap_lines = [
                f"• [Q{g.query_id} | {g.intent_category}] {g.query_text} — "
                f"Competitors present: {', '.join(g.competitors_present)} (n={g.response_count}, platforms: {', '.join(g.platforms)})"
                for g in comp.visibility_gaps[:15]
            ]
        else:
            gap_lines = ["No query-level visibility gaps detected in the current filter slice."]
        _write_lines(ax, y, gap_lines)
        pdf.savefig(fig)
        plt.close(fig)

        # ---- PAGE 3: Citations & Evidence-Linked GEO/AEO Recommendations ----
        fig, ax, y = _new_page(
            "Citation Intelligence & GEO/AEO Recommendations",
            f"Audit: {payload.audit_name} | Total Citations: {payload.citation_intelligence.total_citations}",
            payload.contains_synthetic_demo,
        )

        y = _write_section_heading(ax, y, "6. Cited Domains & Source Intelligence")
        cit = payload.citation_intelligence
        if cit.by_domain:
            cit_lines = [
                f"• {d.domain} — {d.total_citations} citation(s) ({d.citation_share_pct}% share, "
                f"{d.distinct_responses} response(s)) | {d.source_type_inferred}"
                for d in cit.by_domain[:10]
            ]
        else:
            cit_lines = ["No valid URL citations were found in the collected responses."]
        y = _write_lines(ax, y, cit_lines) - 0.015

        y = _write_section_heading(ax, y, f"7. Evidence-Linked GEO/AEO Recommendations ({len(payload.recommendations)})")
        if payload.recommendations:
            rec_lines: list[str] = []
            for idx, r in enumerate(payload.recommendations[:6], start=1):
                rec_lines.append(
                    f"{idx}. [{r.priority.upper()} | evidence: {r.evidence_strength} | status: {r.status}] {r.title}"
                )
                rec_lines.append(f"   Issue: {r.issue_summary}")
                rec_lines.append(f"   Action: {r.recommended_action}")
                rec_lines.append(f"   Future Metric: {r.target_metric}")
        else:
            rec_lines = ["No active recommendations generated for this audit yet."]
        _write_lines(ax, y, rec_lines, fontsize=8.3, line_step=0.017)
        pdf.savefig(fig)
        plt.close(fig)

        # ---- PAGE 4: Methodology, Provenance & Limitations ----
        fig, ax, y = _new_page(
            "Methodology, Provenance & Limitations",
            f"Audit: {payload.audit_name} | Provenance Scope: {payload.metrics.provenance_scope}",
            payload.contains_synthetic_demo,
        )

        y = _write_section_heading(ax, y, "8. Metric Definitions & Integrity Notes")
        method_lines = [
            "• Brand Mention Rate: distinct responses mentioning target brand / total valid responses in scope.",
            "• Brand Recommendation Rate: distinct responses with explicit_recommendation / total valid responses.",
            "• Competitor Mention Rate: distinct responses mentioning competitor / total valid responses.",
            "• Share of AI Voice: entity response appearances / sum of appearances across all tracked entities.",
            "• Query Coverage: distinct queries where target brand appears / distinct queries with responses.",
            "• Citation Frequency: total unique valid (response_id, normalized_url) citations / total responses.",
        ]
        y = _write_lines(ax, y, method_lines) - 0.015

        y = _write_section_heading(ax, y, "Limitations & Comparability Warnings")
        lim_lines = [f"• {item}" for item in payload.limitations]
        _write_lines(ax, y, lim_lines)
        pdf.savefig(fig)
        plt.close(fig)

    return buffer.getvalue()
