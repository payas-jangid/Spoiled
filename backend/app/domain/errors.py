"""Domain-level errors independent of HTTP or database frameworks."""


class SpoiledError(Exception):
    """Base error for all Spoiled domain and application failures."""


class NotFoundError(SpoiledError):
    """Raised when a requested domain entity does not exist."""


class InvalidProgressError(SpoiledError):
    """Raised when a user progress cursor or unit ordering is invalid."""


class SpoilerBoundaryError(SpoiledError):
    """Raised if an operation attempts to cross an allowed progress boundary."""


class ExternalDependencyError(SpoiledError):
    """Raised when an upstream infrastructure or AI provider fails."""


class UnsupportedSourceError(SpoiledError):
    """Raised when an ingestion job specifies an unsupported source format."""

