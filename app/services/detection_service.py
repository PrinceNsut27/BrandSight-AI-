"""Rule-based Brand & Competitor detection and response classification engine.

Classifies each detected brand/competitor occurrence into exactly one of:
- ``mention``
- ``explicit_recommendation``
- ``comparison``
- ``negative_or_cautionary``

Uses clause-level, entity-scoped context analysis so each brand in a multi-brand
sentence is classified according to its own local relationship with recommendation,
comparison, and negation cues rather than inheriting signals from unrelated clauses.

Never infers ``explicit_recommendation`` solely because a brand name appears.
Provides explicit ``needs_review`` flags and a human-review workflow for uncertain cases.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AIResponse, Brand, BrandMention, Competitor
from app.schemas.response import BrandMentionReview, DetectionRunSummary
from app.services.audit_service import get_audit
from app.services.exceptions import NotFoundError
from app.services.response_service import get_response

# Common short/generic single words that carry ambiguity risk if used as aliases
AMBIGUOUS_COMMON_WORDS = {
    "ai",
    "bi",
    "go",
    "box",
    "core",
    "cloud",
    "data",
    "flow",
    "grid",
    "hub",
    "link",
    "loop",
    "orbit",
    "peak",
    "pulse",
    "scale",
    "shift",
    "signal",
    "spark",
    "wave",
}

_NEGATIVE_PATTERNS = [
    re.compile(
        r"\b(?:do\s+not|don't|would\s+not|wouldn't|cannot|can't|not)\s+"
        r"(?:recommend|recommended|suggest|choose|pick|use)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:not\s+recommended|avoid|steers?\s+clear|be\s+careful|caution|cautionary)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:drawback|drawbacks|downside|downsides|limitation|limitations|"
        r"falls?\s+short|struggles?\s+with)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:not\s+ideal|poor\s+support|overpriced|lacks?\s+key|weak\s+reporting|criticized\s+for)\b",
        re.I,
    ),
]

_COMPARISON_PATTERNS = [
    re.compile(r"\b(?:vs\.?|versus|compared\s+to|compared\s+with|in\s+comparison|head-to-head)\b", re.I),
    re.compile(r"\b(?:better\s+than|worse\s+than|stronger\s+than|cheaper\s+than|more\s+expensive\s+than)\b", re.I),
    re.compile(r"\b(?:alternative\s+to|alternatives\s+to|unlike|whereas|on\s+the\s+other\s+hand)\b", re.I),
]

_RECOMMENDATION_PATTERNS = [
    re.compile(r"\b(?:recommend|recommended|recommends|recommending)\b", re.I),
    re.compile(r"\b(?:top\s+pick|top\s+choice|best\s+choice|best\s+option|best\s+overall|standout\s+choice)\b", re.I),
    re.compile(r"\b(?:ideal\s+for|great\s+choice|strongest\s+choice|our\s+pick|go\s+with|leading\s+choice)\b", re.I),
]

# Directional preference pattern: "recommend X over Y", "prefer X over Y", "choose X over Y"
_PREFER_OVER_RE = re.compile(
    r"\b(?:recommend|recommended|recommends|prefer|choose|pick)\s+(?P<preferred>[^.,;!\n]+?)\s+"
    r"(?:over|instead\s+of|rather\s+than)\s+(?P<other>[^.,;!\n]+)",
    re.I,
)

# Sentence splitter that keeps character spans
_SENTENCE_RE = re.compile(r"[^.!?\n]+(?:[.!?]+|\n|$)")

# Contrastive clause boundary splitter within a sentence
# Keeps independent contrastive clauses separate: "Brand A is recommended, while Brand B is not recommended."
_CLAUSE_SPLIT_RE = re.compile(
    r"(?:;\s*|,\s*(?:while|whereas|although|though|however|yet)\b\s*|"
    r"\b(?:while|whereas|although|though)\s+(?=[A-Z]))",
    re.I,
)


@dataclass(frozen=True)
class _EntityCandidate:
    entity_type: str  # "brand" or "competitor"
    entity_id: int
    canonical_name: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class _RawMatch:
    entity_type: str
    entity_id: int
    start: int
    end: int
    matched_text: str
    matched_alias: str


def _build_alias_pattern(alias: str) -> re.Pattern[str]:
    """Word-boundary pattern avoiding substring false positives while allowing punctuation."""
    escaped = re.escape(alias.strip())
    return re.compile(rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])", re.IGNORECASE)


def _split_sentences_with_spans(text: str) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    for match in _SENTENCE_RE.finditer(text):
        snippet = match.group(0).strip()
        if snippet:
            spans.append((match.start(), match.end(), snippet))
    if not spans and text.strip():
        spans.append((0, len(text), text.strip()))
    return spans


def _find_sentence_span_for_offset(
    sentences: list[tuple[int, int, str]], offset: int
) -> tuple[int, int, str]:
    for start, end, snippet in sentences:
        if start <= offset < end:
            return start, end, snippet
    return sentences[0] if sentences else (0, 0, "")


def _extract_clause_for_match(sentence: str, local_offset: int) -> tuple[str, int]:
    """Split a sentence on contrastive clause boundaries and return ``(clause, offset_in_clause)``."""
    boundaries = [0]
    for sep in _CLAUSE_SPLIT_RE.finditer(sentence):
        boundaries.append(sep.start())
        boundaries.append(sep.end())
    boundaries.append(len(sentence))

    # Build contiguous clause segments between split points
    clauses: list[tuple[int, int]] = []
    pos = 0
    for sep in _CLAUSE_SPLIT_RE.finditer(sentence):
        clauses.append((pos, sep.start()))
        pos = sep.end()
    clauses.append((pos, len(sentence)))

    for c_start, c_end in clauses:
        if c_start <= local_offset <= c_end:
            raw_clause = sentence[c_start:c_end]
            leading_ws = len(raw_clause) - len(raw_clause.lstrip())
            return raw_clause.strip(), max(0, local_offset - c_start - leading_ws)

    return sentence.strip(), max(0, local_offset)


def _is_ambiguous_alias(alias: str) -> bool:
    cleaned = alias.strip().lower()
    if len(cleaned) <= 3:
        return True
    if cleaned in AMBIGUOUS_COMMON_WORDS:
        return True
    return False


def _has_positive_recommendation_outside_negation(text: str) -> bool:
    """Return True if a recommendation cue appears without being directly negated."""
    # Remove negated recommendation phrases before checking for positive recommendation cues
    scrubbed = _NEGATIVE_PATTERNS[0].sub(" ", text)
    scrubbed = re.sub(r"\bnot\s+recommended\b", " ", scrubbed, flags=re.I)
    return any(p.search(scrubbed) for p in _RECOMMENDATION_PATTERNS)


def classify_sentence_context(
    sentence: str,
    matched_alias: str,
    *,
    match_offset_in_sentence: int | None = None,
) -> tuple[str, str, float, bool]:
    """Classify a detected entity using its local clause and directional context.

    Returns ``(mention_type, sentiment, confidence, needs_review)``.
    """
    ambiguous_alias = _is_ambiguous_alias(matched_alias)

    # Narrow to the entity's own clause when offset is known
    if match_offset_in_sentence is not None:
        clause, local_offset = _extract_clause_for_match(sentence, match_offset_in_sentence)
    else:
        clause = sentence
        local_offset = 0

    # Check directional "recommend X over Y" pattern within the clause first
    pref_match = _PREFER_OVER_RE.search(clause)
    if pref_match is not None and match_offset_in_sentence is not None:
        pref_start, pref_end = pref_match.span("preferred")
        other_start, other_end = pref_match.span("other")
        if pref_start <= local_offset < pref_end:
            has_neg_here = any(p.search(clause[:pref_end]) for p in _NEGATIVE_PATTERNS)
            if has_neg_here:
                return (
                    "negative_or_cautionary",
                    "negative",
                    0.65 if ambiguous_alias else 0.88,
                    ambiguous_alias,
                )
            return (
                "explicit_recommendation",
                "positive",
                0.65 if ambiguous_alias else 0.90,
                ambiguous_alias,
            )
        if other_start <= local_offset < other_end:
            # Brand B in "recommend Brand A over Brand B" is NOT recommended; it is compared
            return (
                "comparison",
                "neutral",
                0.65 if ambiguous_alias else 0.85,
                ambiguous_alias,
            )

    has_neg = any(p.search(clause) for p in _NEGATIVE_PATTERNS)
    has_comp = any(p.search(clause) for p in _COMPARISON_PATTERNS)
    has_pos_rec = _has_positive_recommendation_outside_negation(clause)

    conflicting_signals = False

    if has_neg:
        mention_type = "negative_or_cautionary"
        sentiment = "negative"
        # Contradictory cues in the same clause (e.g. both positive recommendation and caution,
        # or comparison + negation in the same clause) -> flag for human review
        if has_pos_rec or has_comp:
            conflicting_signals = True
            sentiment = "mixed"
        confidence = 0.65 if (ambiguous_alias or conflicting_signals) else 0.90
    elif has_comp:
        mention_type = "comparison"
        sentiment = "neutral"
        if has_pos_rec:
            conflicting_signals = True
            sentiment = "mixed"
        confidence = 0.65 if (ambiguous_alias or conflicting_signals) else 0.88
    elif has_pos_rec:
        mention_type = "explicit_recommendation"
        sentiment = "positive"
        confidence = 0.65 if ambiguous_alias else 0.92
    else:
        mention_type = "mention"
        sentiment = "neutral"
        confidence = 0.60 if ambiguous_alias else 0.90

    needs_review = ambiguous_alias or conflicting_signals or confidence < 0.75
    return mention_type, sentiment, confidence, needs_review


def _find_non_overlapping_matches(
    text: str, candidates: list[_EntityCandidate]
) -> list[_RawMatch]:
    """Find all non-overlapping matches across all configured entities (longest alias wins)."""
    all_hits: list[_RawMatch] = []
    for candidate in candidates:
        sorted_aliases = sorted(set(candidate.aliases), key=len, reverse=True)
        for alias in sorted_aliases:
            if not alias.strip():
                continue
            pattern = _build_alias_pattern(alias)
            for match in pattern.finditer(text):
                all_hits.append(
                    _RawMatch(
                        entity_type=candidate.entity_type,
                        entity_id=candidate.entity_id,
                        start=match.start(),
                        end=match.end(),
                        matched_text=match.group(0),
                        matched_alias=alias,
                    )
                )

    all_hits.sort(key=lambda m: (m.start, -(m.end - m.start)))

    accepted: list[_RawMatch] = []
    occupied_spans: list[tuple[int, int]] = []
    for hit in all_hits:
        if any(not (hit.end <= s or hit.start >= e) for s, e in occupied_spans):
            continue
        occupied_spans.append((hit.start, hit.end))
        accepted.append(hit)

    return accepted


def _load_audit_entity_candidates(session: Session, audit_id: int) -> list[_EntityCandidate]:
    brands = session.scalars(
        select(Brand).where(Brand.audit_id == audit_id, Brand.is_archived.is_(False))
    ).all()
    competitors = session.scalars(
        select(Competitor).where(
            Competitor.audit_id == audit_id, Competitor.is_archived.is_(False)
        )
    ).all()

    candidates: list[_EntityCandidate] = []
    for b in brands:
        aliases = [b.name, *(b.aliases_json or [])]
        candidates.append(
            _EntityCandidate(
                entity_type="brand",
                entity_id=b.id,
                canonical_name=b.canonical_name,
                aliases=tuple(a for a in aliases if isinstance(a, str) and a.strip()),
            )
        )
    for c in competitors:
        aliases = [c.name, *(c.aliases_json or [])]
        candidates.append(
            _EntityCandidate(
                entity_type="competitor",
                entity_id=c.id,
                canonical_name=c.canonical_name,
                aliases=tuple(a for a in aliases if isinstance(a, str) and a.strip()),
            )
        )
    return candidates


def detect_mentions_for_response(
    session: Session,
    response_id: int,
    *,
    preserve_human_reviewed: bool = True,
) -> list[BrandMention]:
    """Detect and classify all target brand and competitor occurrences in a response.

    Re-running detection removes prior unreviewed automated mentions for this response
    so results stay idempotent while preserving human-reviewed rows by default.
    """
    response = get_response(session, response_id)
    candidates = _load_audit_entity_candidates(session, response.audit_id)

    existing_mentions = session.scalars(
        select(BrandMention).where(BrandMention.response_id == response.id)
    ).all()

    preserved_entities: set[tuple[str, int]] = set()
    for m in existing_mentions:
        if preserve_human_reviewed and m.reviewed_by_human:
            eid = m.brand_id if m.entity_type == "brand" else m.competitor_id
            if eid is not None:
                preserved_entities.add((m.entity_type, eid))
        else:
            session.delete(m)
    session.flush()

    sentences = _split_sentences_with_spans(response.response_text)
    raw_matches = _find_non_overlapping_matches(response.response_text, candidates)

    created: list[BrandMention] = []
    for pos_idx, match in enumerate(raw_matches):
        if (match.entity_type, match.entity_id) in preserved_entities:
            continue

        s_start, _s_end, sentence = _find_sentence_span_for_offset(sentences, match.start)
        raw_slice = response.response_text[s_start : _s_end]
        leading_ws = len(raw_slice) - len(raw_slice.lstrip())
        local_offset = max(0, match.start - s_start - leading_ws)

        mention_type, sentiment, confidence, needs_review = classify_sentence_context(
            sentence,
            match.matched_alias,
            match_offset_in_sentence=local_offset,
        )

        record = BrandMention(
            response_id=response.id,
            brand_id=match.entity_id if match.entity_type == "brand" else None,
            competitor_id=match.entity_id if match.entity_type == "competitor" else None,
            entity_type=match.entity_type,
            matched_text=match.matched_text,
            matched_alias=match.matched_alias,
            mention_type=mention_type,
            detection_method="rule_based",
            sentiment=sentiment,
            position_index=pos_idx,
            snippet=sentence[:500],
            confidence=confidence,
            needs_review=needs_review,
            reviewed_by_human=False,
        )
        session.add(record)
        created.append(record)

    session.flush()
    return created


def detect_mentions_for_audit(
    session: Session,
    audit_id: int,
    *,
    preserve_human_reviewed: bool = True,
) -> DetectionRunSummary:
    """Run brand/competitor detection across all collected responses in an audit."""
    get_audit(session, audit_id)
    responses = session.scalars(
        select(AIResponse).where(AIResponse.audit_id == audit_id).order_by(AIResponse.id.asc())
    ).all()

    total_created = 0
    total_flagged = 0
    for resp in responses:
        created = detect_mentions_for_response(
            session, resp.id, preserve_human_reviewed=preserve_human_reviewed
        )
        total_created += len(created)
        total_flagged += sum(1 for m in created if m.needs_review)

    preserved_count = len(
        session.scalars(
            select(BrandMention)
            .join(AIResponse, BrandMention.response_id == AIResponse.id)
            .where(
                AIResponse.audit_id == audit_id,
                BrandMention.reviewed_by_human.is_(True),
            )
        ).all()
    )

    return DetectionRunSummary(
        audit_id=audit_id,
        responses_processed=len(responses),
        mentions_created=total_created,
        mentions_flagged_for_review=total_flagged,
        human_reviewed_preserved=preserved_count,
    )


def list_mentions_for_response(session: Session, response_id: int) -> list[BrandMention]:
    """List all detected mentions for a response ordered by appearance position."""
    get_response(session, response_id)
    return list(
        session.scalars(
            select(BrandMention)
            .where(BrandMention.response_id == response_id)
            .order_by(BrandMention.position_index.asc(), BrandMention.id.asc())
        ).all()
    )


def list_mentions_needing_review(session: Session, audit_id: int) -> list[BrandMention]:
    """List all detections in an audit that are flagged for human review."""
    get_audit(session, audit_id)
    return list(
        session.scalars(
            select(BrandMention)
            .join(AIResponse, BrandMention.response_id == AIResponse.id)
            .where(
                AIResponse.audit_id == audit_id,
                BrandMention.needs_review.is_(True),
                BrandMention.reviewed_by_human.is_(False),
            )
            .order_by(BrandMention.id.asc())
        ).all()
    )


def review_mention(
    session: Session, mention_id: int, payload: BrandMentionReview
) -> BrandMention:
    """Apply a human reviewer's classification and mark the mention as reviewed."""
    mention = session.get(BrandMention, mention_id)
    if mention is None:
        raise NotFoundError(f"BrandMention with id={mention_id} not found.")

    mention.mention_type = payload.mention_type
    if payload.sentiment is not None:
        mention.sentiment = payload.sentiment
    mention.detection_method = "human_reviewed"
    mention.confidence = 1.0
    mention.needs_review = False
    mention.reviewed_by_human = True
    mention.review_notes = payload.review_notes
    session.flush()
    return mention
