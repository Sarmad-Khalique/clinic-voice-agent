from datetime import datetime

from sqlalchemy import func, select

from clinic_api.domain.errors import CallNotFound
from clinic_api.models import Call, CallTurn, Message
from clinic_api.repositories.base import EntityRepository, Repository

LATENCY_COLUMNS = ("e2e_latency_ms", "llm_ttft_ms", "tts_ttfb_ms")


class CallRepository(EntityRepository[Call]):
    model = Call
    not_found = CallNotFound


class CallTurnRepository(Repository[CallTurn, int]):
    model = CallTurn

    def latency_percentiles(
        self, *, since: datetime | None = None
    ) -> dict[str, tuple[int, float | None, float | None]]:
        """(count, median, p95) per latency column, in one query. NULLs (turns without that
        measurement) are ignored, as Postgres aggregates do."""
        columns = [getattr(CallTurn, name) for name in LATENCY_COLUMNS]
        query = select(
            *(
                expr
                for column in columns
                for expr in (
                    func.count(column),
                    func.percentile_cont(0.5).within_group(column),
                    func.percentile_cont(0.95).within_group(column),
                )
            )
        )
        if since is not None:
            query = query.where(CallTurn.created_at >= since)
        row = self.session.execute(query).one()
        return {name: tuple(row[i * 3 : i * 3 + 3]) for i, name in enumerate(LATENCY_COLUMNS)}


class MessageRepository(Repository[Message, int]):
    model = Message
