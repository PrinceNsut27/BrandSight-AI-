"""Shared normalization and validation utilities for schemas and services."""

from __future__ import annotations

import re
from urllib.parse import urlparse

import tldextract

# Offline-safe extractor using bundled Public Suffix List snapshot.
_OFFLINE_EXTRACTOR = tldextract.TLDExtract(suffix_list_urls=None)

_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))+$"
)


def normalize_whitespace(value: str) -> str:
    """Trim outer whitespace and collapse internal whitespace runs."""
    return " ".join(value.strip().split())


def normalize_canonical_name(name: str) -> str:
    """Return a canonical lowercase key for brand/competitor deduplication."""
    cleaned = normalize_whitespace(name)
    if not cleaned:
        raise ValueError("Name cannot be blank.")
    return cleaned.lower()


def normalize_query_text(query_text: str) -> str:
    """Return a normalized lowercase representation of a search query."""
    cleaned = normalize_whitespace(query_text)
    if not cleaned:
        raise ValueError("Query text cannot be blank.")
    return cleaned.lower()


def normalize_aliases(aliases: list[str] | None) -> list[str]:
    """Trim, drop empty values, and deduplicate aliases case-insensitively."""
    if not aliases:
        return []
    seen: set[str] = set()
    result: list[str] = []
    for raw in aliases:
        if not isinstance(raw, str):
            continue
        cleaned = normalize_whitespace(raw)
        if not cleaned:
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


def validate_http_url(url: str | None) -> str | None:
    """Validate and normalize an HTTP/HTTPS website URL.

    Returns None if ``url`` is None or empty whitespace.
    Raises ValueError if the scheme or hostname is invalid.
    """
    if url is None:
        return None
    cleaned = url.strip()
    if not cleaned:
        return None

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Website URL must start with http:// or https://.")
    if not parsed.netloc or not parsed.hostname:
        raise ValueError("Website URL must include a valid hostname.")

    hostname = parsed.hostname.lower().rstrip(".")
    if not _HOSTNAME_RE.match(hostname):
        raise ValueError(f"Website URL contains an invalid domain: '{hostname}'.")

    normalized_scheme = parsed.scheme.lower()
    netloc = hostname + (f":{parsed.port}" if parsed.port else "")
    path = parsed.path.rstrip("/") if parsed.path and parsed.path != "/" else ""
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{normalized_scheme}://{netloc}{path}{query}"


def extract_domain(url: str | None) -> str | None:
    """Extract the normalized registered domain (or hostname) from a validated URL."""
    if not url:
        return None
    parsed = urlparse(url)
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        return None
    extracted = _OFFLINE_EXTRACTOR(hostname)
    if extracted.domain and extracted.suffix:
        return f"{extracted.domain}.{extracted.suffix}"
    return hostname
