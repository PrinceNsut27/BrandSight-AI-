"""Citation extraction and source intelligence service.

Extracts strictly URLs actually present in collected AI response text.
Never fabricates, enriches, or invents missing citations.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from urllib.parse import urlparse, urlunparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AIResponse, Brand, Citation, Competitor
from app.schemas.analytics import (
    AnalyticsFilter,
    CitationExtractionSummary,
    CitationIntelligenceReport,
    DomainCitationStat,
    SliceCitationStat,
    URLCitationStat,
)
from app.schemas.common import extract_domain, validate_http_url
from app.services.analytics_helpers import (
    build_sample_caveats,
    determine_provenance_scope,
    load_filtered_responses,
)
from app.services.audit_service import get_audit
from app.services.response_service import get_response

# Matches candidate http:// or https:// URLs in free text
_URL_CANDIDATE_RE = re.compile(r"https?://[^\s<>\"'{}|\\^`\[\]]+", re.IGNORECASE)
_TRAILING_PUNCT = ".,;:!?)]}\"'"

_COMMUNITY_DOMAINS = {
    "reddit.com",
    "quora.com",
    "stackoverflow.com",
    "medium.com",
    "substack.com",
    "github.com",
    "youtube.com",
    "linkedin.com",
    "x.com",
    "twitter.com",
}

_REVIEW_DIRECTORY_DOMAINS = {
    "g2.com",
    "capterra.com",
    "trustradius.com",
    "trustpilot.com",
    "gartner.com",
    "forrester.com",
    "softwareadvice.com",
    "getapp.com",
}


def normalize_citation_url(raw_url: str) -> tuple[str, str]:
    """Validate and normalize a citation URL, returning ``(normalized_url, domain)``.

    Strips trailing punctuation and URL fragments while preserving query parameters.
    Raises ValueError for malformed URLs.
    """
    cleaned = raw_url.strip().rstrip(_TRAILING_PUNCT)
    # Remove fragment before validating
    parsed = urlparse(cleaned)
    without_fragment = urlunparse(
        (parsed.scheme, parsed.netloc, parsed.path, parsed.params, parsed.query, "")
    )
    validated = validate_http_url(without_fragment)
    if not validated:
        raise ValueError("Empty or invalid URL.")
    domain = extract_domain(validated)
    if not domain:
        raise ValueError("Unable to extract valid domain.")
    return validated, domain


def infer_source_type(
    domain: str,
    brand_domains: set[str],
    competitor_domains: set[str],
) -> str:
    """Return a clearly labelled inferred source-type classification based on domain evidence."""
    d = domain.lower()
    if d in brand_domains:
        return "inferred:brand_owned"
    if d in competitor_domains:
        return "inferred:competitor_owned"
    if d in _REVIEW_DIRECTORY_DOMAINS:
        return "inferred:review_or_directory"
    if d in _COMMUNITY_DOMAINS:
        return "inferred:community_or_ugc"
    if d.endswith(".gov") or d.endswith(".edu") or d == "wikipedia.org":
        return "inferred:reference_or_institutional"
    return "inferred:unclassified_third_party"


def extract_citations_for_response(
    session: Session, response_id: int
) -> tuple[list[Citation], int, int]:
    """Extract, validate, and deduplicate actual URLs from one collected AI response.

    Returns ``(created_citations, duplicate_urls_skipped, malformed_urls_ignored)``.
    Duplicate policy: deduplicates by ``(response_id, normalized_url)`` within a response.
    """
    response = get_response(session, response_id)

    # Idempotent re-extraction: clear prior extracted citations for this response
    existing = session.scalars(
        select(Citation).where(Citation.response_id == response.id)
    ).all()
    for row in existing:
        session.delete(row)
    session.flush()

    candidates = _URL_CANDIDATE_RE.findall(response.response_text or "")
    seen_normalized: set[str] = set()
    created: list[Citation] = []
    duplicates_skipped = 0
    malformed_ignored = 0

    for raw_match in candidates:
        raw_clean = raw_match.rstrip(_TRAILING_PUNCT)
        try:
            normalized_url, domain = normalize_citation_url(raw_clean)
        except ValueError:
            malformed_ignored += 1
            continue

        if normalized_url in seen_normalized:
            duplicates_skipped += 1
            continue

        seen_normalized.add(normalized_url)
        citation = Citation(
            response_id=response.id,
            raw_url=raw_clean,
            normalized_url=normalized_url,
            domain=domain,
            position_index=len(created),
            is_valid_url=True,
        )
        session.add(citation)
        created.append(citation)

    session.flush()
    return created, duplicates_skipped, malformed_ignored


def extract_citations_for_audit(
    session: Session, audit_id: int
) -> CitationExtractionSummary:
    """Extract and store actual citations across all collected responses in an audit."""
    get_audit(session, audit_id)
    responses = session.scalars(
        select(AIResponse).where(AIResponse.audit_id == audit_id).order_by(AIResponse.id.asc())
    ).all()

    total_created = 0
    total_dups = 0
    total_malformed = 0
    for resp in responses:
        created, dups, malformed = extract_citations_for_response(session, resp.id)
        total_created += len(created)
        total_dups += dups
        total_malformed += malformed

    return CitationExtractionSummary(
        audit_id=audit_id,
        responses_processed=len(responses),
        citations_extracted=total_created,
        duplicate_urls_skipped=total_dups,
        malformed_urls_ignored=total_malformed,
    )


def analyze_citations(
    session: Session,
    audit_id: int,
    filters: AnalyticsFilter | None = None,
) -> CitationIntelligenceReport:
    """Compute URL, domain, platform, and intent citation analytics from stored citations."""
    flt = filters or AnalyticsFilter()
    responses = load_filtered_responses(session, audit_id, flt)
    provenance_scope = determine_provenance_scope(responses, flt.provenance)
    caveats = build_sample_caveats(responses, provenance_scope)
    caveats.append(
        "Citations reflect URLs explicitly present in collected responses; "
        "a citation does not prove causal influence on AI recommendations."
    )

    brands = session.scalars(
        select(Brand).where(Brand.audit_id == audit_id, Brand.is_archived.is_(False))
    ).all()
    competitors = session.scalars(
        select(Competitor).where(
            Competitor.audit_id == audit_id, Competitor.is_archived.is_(False)
        )
    ).all()

    brand_domains = {b.domain.lower() for b in brands if b.domain}
    competitor_domains = {c.domain.lower() for c in competitors if c.domain}
    brand_names = {b.id: b.name for b in brands}
    comp_names = {c.id: c.name for c in competitors}

    n_responses = len(responses)
    responses_with_citations = 0
    total_citations = 0

    url_counts: Counter[tuple[str, str]] = Counter()
    url_responses: dict[tuple[str, str], set[int]] = defaultdict(set)

    domain_counts: Counter[str] = Counter()
    domain_responses: dict[str, set[int]] = defaultdict(set)
    domain_entities: dict[str, set[str]] = defaultdict(set)

    platform_resp_counts: Counter[tuple[str, str]] = Counter()
    platform_cit_counts: Counter[tuple[str, str]] = Counter()
    platform_domains: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)

    intent_resp_counts: Counter[str] = Counter()
    intent_cit_counts: Counter[str] = Counter()
    intent_domains: dict[str, Counter[str]] = defaultdict(Counter)

    for resp in responses:
        p_key = (str(resp.platform_id), resp.platform.name if resp.platform else f"Platform {resp.platform_id}")
        intent_key = resp.query.intent_category if resp.query else "unknown"
        platform_resp_counts[p_key] += 1
        intent_resp_counts[intent_key] += 1

        valid_cits = [c for c in resp.citations if c.is_valid_url]
        if valid_cits:
            responses_with_citations += 1

        # Collect detected entities in this response for citation-to-mention association
        resp_entities: set[str] = set()
        for m in resp.brand_mentions:
            if m.brand_id and m.brand_id in brand_names:
                resp_entities.add(brand_names[m.brand_id])
            elif m.competitor_id and m.competitor_id in comp_names:
                resp_entities.add(comp_names[m.competitor_id])

        for cit in valid_cits:
            total_citations += 1
            u_key = (cit.normalized_url, cit.domain)
            url_counts[u_key] += 1
            url_responses[u_key].add(resp.id)

            domain_counts[cit.domain] += 1
            domain_responses[cit.domain].add(resp.id)
            domain_entities[cit.domain].update(resp_entities)

            platform_cit_counts[p_key] += 1
            platform_domains[p_key][cit.domain] += 1

            intent_cit_counts[intent_key] += 1
            intent_domains[intent_key][cit.domain] += 1

    citations_per_response = (
        round(total_citations / n_responses, 4) if n_responses > 0 else 0.0
    )

    by_url = [
        URLCitationStat(
            normalized_url=norm_url,
            domain=dom,
            citation_count=cnt,
            distinct_responses=len(url_responses[(norm_url, dom)]),
            source_type_inferred=infer_source_type(dom, brand_domains, competitor_domains),
        )
        for (norm_url, dom), cnt in url_counts.most_common()
    ]

    by_domain = [
        DomainCitationStat(
            domain=dom,
            total_citations=cnt,
            distinct_responses=len(domain_responses[dom]),
            citation_share_pct=round((cnt / total_citations) * 100.0, 2)
            if total_citations > 0
            else 0.0,
            source_type_inferred=infer_source_type(dom, brand_domains, competitor_domains),
            associated_entities=sorted(domain_entities[dom]),
        )
        for dom, cnt in domain_counts.most_common()
    ]

    by_platform = [
        SliceCitationStat(
            slice_key=p_key[0],
            slice_label=p_key[1],
            response_count=resp_cnt,
            citation_count=platform_cit_counts[p_key],
            citations_per_response=round(platform_cit_counts[p_key] / resp_cnt, 4)
            if resp_cnt > 0
            else 0.0,
            top_domains=[d for d, _ in platform_domains[p_key].most_common(5)],
        )
        for p_key, resp_cnt in sorted(platform_resp_counts.items(), key=lambda x: x[0][1])
    ]

    by_intent = [
        SliceCitationStat(
            slice_key=i_key,
            slice_label=i_key,
            response_count=resp_cnt,
            citation_count=intent_cit_counts[i_key],
            citations_per_response=round(intent_cit_counts[i_key] / resp_cnt, 4)
            if resp_cnt > 0
            else 0.0,
            top_domains=[d for d, _ in intent_domains[i_key].most_common(5)],
        )
        for i_key, resp_cnt in sorted(intent_resp_counts.items())
    ]

    return CitationIntelligenceReport(
        audit_id=audit_id,
        sample_size=n_responses,
        responses_with_citations=responses_with_citations,
        total_citations=total_citations,
        citations_per_response=citations_per_response,
        provenance_scope=provenance_scope,
        by_url=by_url,
        by_domain=by_domain,
        by_platform=by_platform,
        by_intent=by_intent,
        caveats=caveats,
    )
