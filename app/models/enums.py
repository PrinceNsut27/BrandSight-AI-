"""Domain value constants and SQL check-constraint helpers."""

AUDIT_STATUSES = ("draft", "active", "completed", "archived")

INTENT_CATEGORIES = (
    "informational",
    "commercial_investigation",
    "transactional",
    "comparison",
    "recommendation",
    "local_discovery",
)

PROVENANCE_VALUES = ("manual", "api", "synthetic_demo")

PROVENANCE_SCOPES = ("manual", "api", "synthetic_demo", "mixed", "all")

ENTITY_TYPES = ("brand", "competitor")

MENTION_TYPES = (
    "mention",
    "explicit_recommendation",
    "comparison",
    "negative_or_cautionary",
)

DETECTION_METHODS = ("rule_based", "human_reviewed", "model_assisted")

SENTIMENT_VALUES = ("positive", "neutral", "negative", "mixed")

METRIC_NAMES = (
    "brand_mention_rate",
    "brand_recommendation_rate",
    "competitor_mention_rate",
    "share_of_ai_voice",
    "query_coverage",
    "citation_frequency",
)

PRIORITY_VALUES = ("high", "medium", "low")

EVIDENCE_STRENGTH_VALUES = ("strong", "moderate", "limited", "preliminary")

RECOMMENDATION_STATUSES = ("open", "accepted", "in_progress", "completed", "dismissed")


def sql_in_clause(column_name: str, values: tuple[str, ...], allow_null: bool = False) -> str:
    """Build a deterministic SQL CHECK IN (...) expression."""
    quoted = ", ".join(f"'{v}'" for v in values)
    expr = f"{column_name} IN ({quoted})"
    if allow_null:
        return f"({column_name} IS NULL OR {expr})"
    return expr
