from datetime import date, datetime, timedelta

from factories import TZ, future_weekday, local_dt, make_patient, make_provider, make_slot

from clinic_api.models import Appointment


def available(client, **params):
    return client.get("/slots/available", params=params)


def test_returns_at_most_three_slots_in_time_order(client, db):
    day = future_weekday()
    provider = make_provider(db)
    for hhmm in ["11:00", "09:00", "10:30", "09:30", "10:00"]:
        make_slot(db, provider, local_dt(day, hhmm))

    response = available(client, start_date=day.isoformat(), end_date=day.isoformat())

    assert response.status_code == 200
    starts = [s["start_local"] for s in response.json()]
    assert starts == [
        local_dt(day, "09:00").isoformat(),
        local_dt(day, "09:30").isoformat(),
        local_dt(day, "10:00").isoformat(),
    ]


def test_slot_includes_provider_and_utc_times(client, db):
    day = future_weekday()
    provider = make_provider(db, name="Dr. James Carter")
    slot = make_slot(db, provider, local_dt(day, "09:00"))

    [body] = available(client, start_date=day.isoformat(), end_date=day.isoformat()).json()

    assert body["id"] == slot.id
    assert body["provider_id"] == provider.id
    assert body["provider_name"] == "Dr. James Carter"
    assert datetime.fromisoformat(body["start_at"]) == local_dt(day, "09:00")
    assert datetime.fromisoformat(body["end_at"]) == local_dt(day, "09:30")
    assert body["start_local"] == local_dt(day, "09:00").isoformat()


def test_booked_slots_are_excluded(client, db):
    day = future_weekday()
    provider = make_provider(db)
    taken = make_slot(db, provider, local_dt(day, "09:00"))
    free = make_slot(db, provider, local_dt(day, "09:30"))
    db.add(Appointment(patient_id=make_patient(db).id, slot_id=taken.id))
    db.commit()

    ids = [
        s["id"]
        for s in available(client, start_date=day.isoformat(), end_date=day.isoformat()).json()
    ]

    assert ids == [free.id]


def test_cancelled_booking_frees_the_slot(client, db):
    day = future_weekday()
    provider = make_provider(db)
    slot = make_slot(db, provider, local_dt(day, "09:00"))
    db.add(Appointment(patient_id=make_patient(db).id, slot_id=slot.id, status="cancelled"))
    db.commit()

    ids = [
        s["id"]
        for s in available(client, start_date=day.isoformat(), end_date=day.isoformat()).json()
    ]

    assert ids == [slot.id]


def test_past_slots_are_excluded(client, db):
    provider = make_provider(db)
    now = datetime.now(TZ)
    make_slot(db, provider, now - timedelta(hours=1))
    upcoming = make_slot(db, provider, now + timedelta(hours=1))

    today = now.date().isoformat()
    ids = [s["id"] for s in available(client, start_date=today, end_date=today).json()]

    assert ids == [upcoming.id]


def test_end_date_is_inclusive(client, db):
    day = future_weekday()
    next_day = day + timedelta(days=1)
    provider = make_provider(db)
    later = make_slot(db, provider, local_dt(next_day, "16:30"))

    ids = [
        s["id"]
        for s in available(
            client, start_date=next_day.isoformat(), end_date=next_day.isoformat()
        ).json()
    ]

    assert ids == [later.id]


def test_filter_by_provider(client, db):
    day = future_weekday()
    malik = make_provider(db, name="Dr. Ayesha Malik")
    carter = make_provider(db, name="Dr. James Carter")
    make_slot(db, malik, local_dt(day, "09:00"))
    carter_slot = make_slot(db, carter, local_dt(day, "09:30"))

    response = available(
        client, start_date=day.isoformat(), end_date=day.isoformat(), provider_id=carter.id
    )

    assert [s["id"] for s in response.json()] == [carter_slot.id]


def test_filter_by_time_of_day_window(client, db):
    day = future_weekday()
    provider = make_provider(db)
    make_slot(db, provider, local_dt(day, "09:00"))
    afternoon = make_slot(db, provider, local_dt(day, "14:00"))
    make_slot(db, provider, local_dt(day, "16:30"))

    response = available(
        client,
        start_date=day.isoformat(),
        end_date=day.isoformat(),
        earliest="12:00",
        latest="16:00",
    )

    assert [s["id"] for s in response.json()] == [afternoon.id]


def test_no_slots_returns_empty_list(client, db):
    day = future_weekday()

    response = available(client, start_date=day.isoformat(), end_date=day.isoformat())

    assert response.status_code == 200
    assert response.json() == []


def test_local_time_follows_daylight_saving(client, db):
    """New York shifts by an hour in summer; a 9 AM slot must still read as 9 AM."""
    summer, winter = date(2027, 7, 7), date(2027, 1, 6)
    provider = make_provider(db)
    for day in (summer, winter):
        make_slot(db, provider, local_dt(day, "09:00"))

    for day in (summer, winter):
        [body] = available(client, start_date=day.isoformat(), end_date=day.isoformat()).json()
        assert body["start_local"] == local_dt(day, "09:00").isoformat()
