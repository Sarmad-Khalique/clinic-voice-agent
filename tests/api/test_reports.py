"""Latency report: median and p95 per metric over logged agent turns."""

from datetime import UTC, datetime, timedelta

import pytest

from clinic_api.models import Call, CallTurn, TurnRole


def log_turns(db, e2e_values: list[int | None], *, at: datetime | None = None) -> None:
    call = Call()
    db.add(call)
    db.flush()
    for i, e2e in enumerate(e2e_values):
        turn = CallTurn(
            call_id=call.id,
            role=TurnRole.ASSISTANT,
            text=f"reply {i}",
            e2e_latency_ms=e2e,
            llm_ttft_ms=None if e2e is None else e2e // 2,
            tts_ttfb_ms=None if e2e is None else 200,
        )
        if at is not None:
            turn.created_at = at
        db.add(turn)
    db.add(CallTurn(call_id=call.id, role=TurnRole.USER, text="caller turns have no latency"))
    db.commit()


def test_median_and_p95_per_metric(client, db):
    log_turns(db, [100 * n for n in range(1, 21)])  # 100, 200, ... 2000 ms

    report = client.get("/reports/latency").json()

    assert report["e2e_latency_ms"] == {"turns": 20, "median": 1050, "p95": 1905}
    assert report["llm_ttft_ms"] == {"turns": 20, "median": 525, "p95": 952}
    assert report["tts_ttfb_ms"] == {"turns": 20, "median": 200, "p95": 200}


def test_turns_without_a_measurement_are_not_counted(client, db):
    log_turns(db, [800, None, 1200])

    report = client.get("/reports/latency").json()

    assert report["e2e_latency_ms"] == {"turns": 2, "median": 1000, "p95": 1180}


def test_empty_report_when_nothing_is_logged(client):
    report = client.get("/reports/latency").json()

    assert report["e2e_latency_ms"] == {"turns": 0, "median": None, "p95": None}


def test_since_limits_the_report_to_recent_turns(client, db):
    # e.g. only the test round on the deployed version, not earlier laptop calls
    now = datetime.now(UTC)
    log_turns(db, [5000, 6000], at=now - timedelta(days=2))
    log_turns(db, [700, 900], at=now)

    since = (now - timedelta(hours=1)).isoformat()
    report = client.get("/reports/latency", params={"since": since}).json()

    assert report["e2e_latency_ms"] == {"turns": 2, "median": 800, "p95": 890}


@pytest.mark.parametrize("since", ["yesterday", "2026-13-01"])
def test_invalid_since_is_rejected(client, since):
    assert client.get("/reports/latency", params={"since": since}).status_code == 422
