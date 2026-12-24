"""Domain-level exception hierarchy shared across services, API, and UI."""


class BrandSightError(Exception):
    """Base exception for all BrandSight AI domain errors."""


class ValidationError(BrandSightError):
    """Raised when user input or domain fields fail validation."""


class NotFoundError(BrandSightError):
    """Raised when a requested entity does not exist."""


class DuplicateError(BrandSightError):
    """Raised when creating or updating a record violates uniqueness."""


class BusinessRuleError(BrandSightError):
    """Raised when an operation violates a domain rule (e.g., max 5 competitors)."""
