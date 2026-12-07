from factories import make_patient
from sqlalchemy import select

from clinic_api.models import CallTurn, Message


def start_call(client, **body):
    return client.post("/calls", json={"from_number": "+923001234567", **body})


def test_start_call_returns_id(client):
    response = start_call(client)

    assert response.status_code == 201
    body = response.json()
    assert isinstance(body["id"], int)
    assert body["direction"] == "inbound"
    assert body["started_at"]
    assert body["ended_at"] is None


def test_log_turn_with_latency_metrics(client, db):
    call_id = start_call(client).json()["id"]

    response = client.post(
        f"/calls/{call_id}/turns",
        json={
            "role": "assistant",
            "text": "Thanks for calling.",
            "e2e_latency_ms": 820,
            "llm_ttft_ms": 310,
            "tts_ttfb_ms": 190,
        },
    )

    assert response.status_code == 201
    turn = db.scalars(select(CallTurn)).one()
    assert (turn.call_id, turn.role, turn.e2e_latency_ms) == (call_id, "assistant", 820)


def test_user_turn_without_metrics(client):
    call_id = start_call(client).json()["id"]

    response = client.post(f"/calls/{call_id}/turns", json={"role": "user", "text": "Hi"})

    assert response.status_code == 201


def test_turn_for_unknown_call_returns_404(client):
    response = client.post("/calls/999999/turns", json={"role": "user", "text": "Hi"})

    assert response.status_code == 404
    assert response.json()["detail"] == "call_not_found"


def test_end_call_records_outcome(client):
    call_id = start_call(client).json()["id"]

    response = client.post(f"/calls/{call_id}/end", json={"outcome": "booked"})

    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] == "booked"
    assert body["ended_at"] is not None


def test_end_unknown_call_returns_404(client):
    response = client.post("/calls/999999/end", json={"outcome": "incomplete"})

    assert response.status_code == 404
    assert response.json()["detail"] == "call_not_found"


def test_take_message(client, db):
    call_id = start_call(client).json()["id"]
    patient = make_patient(db)

    response = client.post(
        "/messages",
        json={
            "call_id": call_id,
            "patient_id": patient.id,
            "name": "Sarah Khan",
            "phone": "+923001234567",
            "note": "Please call back about lab results.",
        },
    )

    assert response.status_code == 201
    message = db.scalars(select(Message)).one()
    assert (message.call_id, message.note) == (call_id, "Please call back about lab results.")


def test_take_message_without_call_or_patient(client):
    response = client.post(
        "/messages", json={"name": "Unknown caller", "phone": "+923009999999", "note": "Callback"}
    )

    assert response.status_code == 201


def test_take_message_rejects_invalid_phone(client, db):
    response = client.post(
        "/messages", json={"name": "Usman Tariq", "phone": "2001-01-25", "note": "Call back"}
    )

    assert response.status_code == 422
    assert db.scalars(select(Message)).all() == []


def test_take_message_stores_normalised_phone(client, db):
    client.post(
        "/messages", json={"name": "Sarah Khan", "phone": "+92 300 123-4567", "note": "Call back"}
    )

    assert db.scalars(select(Message)).one().phone == "+923001234567"
