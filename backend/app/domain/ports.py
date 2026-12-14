"""Domain port protocols implemented by infrastructure adapters."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class ProbeResult:
    """Outcome of a single infrastructure readiness check."""

    name: str
    healthy: bool
    detail: str | None = None


class DependencyProbe(Protocol):
    """Port for checking readiness of an external infrastructure dependency."""

    name: str

    async def check(self) -> ProbeResult:
        """Probe the dependency and report its health."""
        ...
