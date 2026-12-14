"""Readiness orchestration service using injected dependency probes."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.ports import DependencyProbe, ProbeResult


@dataclass(frozen=True, slots=True)
class ReadinessReport:
    """Aggregated readiness report across all configured dependencies."""

    ready: bool
    checks: list[ProbeResult]


class ReadinessService:
    """Evaluates application readiness by running registered dependency probes."""

    def __init__(self, probes: Sequence[DependencyProbe]) -> None:
        self._probes = list(probes)

    async def evaluate(self) -> ReadinessReport:
        """Run all probes concurrently and aggregate their results."""
        if not self._probes:
            return ReadinessReport(ready=True, checks=[])

        results = list(await asyncio.gather(*(probe.check() for probe in self._probes)))
        all_healthy = all(result.healthy for result in results)
        return ReadinessReport(ready=all_healthy, checks=results)
