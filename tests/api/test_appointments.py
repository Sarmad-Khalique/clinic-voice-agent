import threading
from datetime import datetime, timedelta

import pytest
from factories import TZ, future_weekday, local_dt, make_patient, make_provider, make_slot
from sqlalchemy import func, select

from clinic_api.domain.errors import SlotUnavailable
from clinic_api.models import Appointment
from clinic_api.services import BookingService


@pytest.fixture
def setup(db):
    provider = make_provider(db, name="Dr. Ayesha Malik")
    patient = make_patient(db)
    slot = make_slot(db, provider, local_dt(future_weekday(), "10:00"))
    return patient, slot


def book(client, patient_id, slot_id, key):
    return client.post(
        "/appointments",
        json={"patient_id": patient_id, "slot_id": slot_id, "idempotency_key": key},
    )


def active_count(db) -> int:
    return db.scalar(
        select(func.count()).select_from(Appointment).where(Appointment.status == "booked")
    )


def test_booking_a_free_slot_creates_appointment(client, db, setup):
    patient, slot = setup

    response = book(client, patient.id, slot.id, "call-1:book:1")

    assert response.status_code == 201
    body = response.json()
    assert body["patient_id"] == patient.id
    assert body["slot_id"] == slot.id
    assert body["status"] == "booked"
    assert body["provider_name"] == "Dr. Ayesha Malik"
    assert body["start_local"] == slot.start_at.astimezone(TZ).isoformat()
    assert active_count(db) == 1


def test_booking_a_taken_slot_returns_409(client, db, setup):
    patient, slot = setup
    other = make_patient(db, name="Ali Raza")
    book(client, other.id, slot.id, "call-1:book:1")

    response = book(client, patient.id, slot.id, "call-2:book:1")

    assert response.status_code == 409
    assert response.json()["detail"] == "slot_unavailable"
    assert active_count(db) == 1


def test_retry_with_same_key_returns_same_appointment(client, db, setup):
    patient, slot = setup
    first = book(client, patient.id, slot.id, "call-1:book:1")

    retry = book(client, patient.id, slot.id, "call-1:book:1")

    assert retry.status_code == 201
    assert retry.json() == first.json()
    assert active_count(db) == 1


def test_same_key_with_different_request_is_rejected(client, db, setup):
    patient, slot = setup
    other_slot = make_slot(db, slot.provider, slot.start_at + timedelta(minutes=30))
    book(client, patient.id, slot.id, "call-1:book:1")

    response = book(client, patient.id, other_slot.id, "call-1:book:1")

    assert response.status_code == 422
    assert response.json()["detail"] == "idempotency_key_reused"
    assert active_count(db) == 1


def test_booking_a_past_slot_returns_409(client, db, setup):
    patient, slot = setup
    past = make_slot(db, slot.provider, datetime.now(TZ) - timedelta(hours=2))

    response = book(client, patient.id, past.id, "call-1:book:1")

    assert response.status_code == 409
    assert response.json()["detail"] == "slot_unavailable"


def test_unknown_slot_returns_404(client, setup):
    patient, _ = setup

    response = book(client, patient.id, 999_999, "call-1:book:1")

    assert response.status_code == 404
    assert response.json()["detail"] == "slot_not_found"


def test_unknown_patient_returns_404(client, setup):
    _, slot = setup

    response = book(client, 999_999, slot.id, "call-1:book:1")

    assert response.status_code == 404
    assert response.json()["detail"] == "patient_not_found"


def test_rebooking_a_cancelled_slot_succeeds(client, db, setup):
    patient, slot = setup
    db.add(Appointment(patient_id=patient.id, slot_id=slot.id, status="cancelled"))
    db.commit()

    response = book(client, patient.id, slot.id, "call-1:book:1")

    assert response.status_code == 201


def test_two_callers_racing_for_one_slot_only_one_wins(session_factory, db, setup):
    """Two callers book the same slot at the same moment with different keys."""
    _, slot = setup
    callers = [make_patient(db, name="Caller One"), make_patient(db, name="Caller Two")]
    barrier = threading.Barrier(len(callers))
    outcomes: list[str] = []

    def attempt(patient_id: int, key: str) -> None:
        with session_factory() as session:
            barrier.wait()
            try:
                BookingService(session).book(
                    patient_id=patient_id, slot_id=slot.id, idempotency_key=key
                )
                outcomes.append("booked")
            except SlotUnavailable:
                outcomes.append("slot_unavailable")

    threads = [
        threading.Thread(target=attempt, args=(p.id, f"call-{p.id}:book:1")) for p in callers
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(outcomes) == ["booked", "slot_unavailable"]
    assert active_count(db) == 1
