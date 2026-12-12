"""Read-only reports over logged calls. Nothing here writes, so nothing commits."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from clinic_api.repositories import CallTurnRepository


@dataclass(frozen=True)
class LatencyStats:
    turns: int
    median: int | None
    p95: int | None


@dataclass(frozen=True)
class LatencyReport:
    e2e_latency_ms: LatencyStats
    llm_ttft_ms: LatencyStats
    tts_ttfb_ms: LatencyStats


def _whole_ms(value: float | None) -> int | None:
    return None if value is None else round(value)


class ReportService:
    def __init__(self, session: Session) -> None:
        self._turns = CallTurnRepository(session)

    def latency(self, *, since: datetime | None = None) -> LatencyReport:
        """Median and p95 of each per-turn latency, optionally only for turns since a time
        (e.g. a test round on the deployed version)."""
        stats = {
            name: LatencyStats(turns=count, median=_whole_ms(median), p95=_whole_ms(p95))
            for name, (count, median, p95) in self._turns.latency_percentiles(since=since).items()
        }
        return LatencyReport(**stats)
