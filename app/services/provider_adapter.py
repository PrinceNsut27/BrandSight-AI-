"""Optional AI provider adapter interface (disabled by default; no paid API required)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.services.exceptions import BusinessRuleError


@dataclass(frozen=True)
class ProviderResponsePayload:
    """Normalized payload returned by an optional, explicitly permitted API adapter."""

    platform_slug: str
    model_name: str
    response_text: str
    geography: str | None = None
    metadata: dict | None = None


class AIProviderAdapter(ABC):
    """Abstract interface for optional API-based response collection.

    Implementations must only be enabled when valid credentials and permitted
    platform terms/access are explicitly configured. BrandSight AI remains
    fully functional via manual entry and CSV import without any API adapter.
    """

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable provider name."""

    @property
    @abstractmethod
    def is_enabled(self) -> bool:
        """Return True only when credentials and permitted access are configured."""

    @abstractmethod
    def fetch_response(self, query_text: str, *, model_name: str | None = None) -> ProviderResponsePayload:
        """Fetch an AI response for ``query_text`` if enabled."""


class DisabledProviderAdapter(AIProviderAdapter):
    """Default no-op adapter ensuring zero unintended or paid API calls."""

    def __init__(self, provider: str = "unconfigured") -> None:
        self._provider = provider

    @property
    def provider_name(self) -> str:
        return self._provider

    @property
    def is_enabled(self) -> bool:
        return False

    def fetch_response(self, query_text: str, *, model_name: str | None = None) -> ProviderResponsePayload:
        raise BusinessRuleError(
            f"Provider adapter '{self._provider}' is disabled. Configure explicit API "
            "credentials and permitted access, or use manual entry / CSV import."
        )
