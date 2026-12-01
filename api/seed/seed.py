"""Reset the database and fill it with fake clinic data. Development only.

    uv run python api/seed/seed.py

Creates 2 doctors, 20 fake patients, 30-minute slots Mon–Fri 09:00–17:00 (clinic local time)
for the next 3 weeks, and books ~20% of future slots so "fully booked" cases exist.
Slot times are relative to today, so re-run it when the data goes stale.
"""

import random
import sys
from datetime import UTC, date, datetime, time, timedelta

from clinic_api.config import get_settings
from clinic_api.db import SessionLocal, truncate_all_tables
from clinic_api.models import Appointment, Patient, Provider, Slot

DAYS_AHEAD = 21
OPEN, CLOSE = time(9, 0), time(17, 0)
SLOT_MINUTES = 30
BOOKED_FRACTION = 0.2

PROVIDERS = [
    ("Dr. Ayesha Malik", "General practice"),
    ("Dr. James Carter", "Family medicine"),
]

# All fake. Two pairs share a date of birth to exercise fuzzy-name ranking.
PATIENTS = [
    ("Sarah Khan", date(1992, 3, 3)),
    ("Ali Raza", date(1985, 7, 20)),
    ("Hamza Ahmed", date(1985, 7, 20)),
    ("Fatima Noor", date(1978, 11, 12)),
    ("Usman Tariq", date(2001, 1, 25)),
    ("Ayesha Siddiqui", date(1995, 6, 8)),
    ("Bilal Hussain", date(1969, 9, 30)),
    ("Zainab Qureshi", date(1988, 2, 14)),
    ("Omar Farooq", date(1999, 12, 1)),
    ("Hina Javed", date(1975, 4, 17)),
    ("Daniel Brooks", date(1983, 8, 22)),
    ("Emily Carter", date(1990, 10, 5)),
    ("Imran Sheikh", date(1960, 5, 9)),
    ("Mariam Aslam", date(2003, 7, 28)),
    ("Kamran Akmal", date(1972, 3, 3)),
    ("Sana Mirza", date(1997, 11, 19)),
    ("Ahmed Nawaz", date(1981, 1, 2)),
    ("Rabia Anwar", date(1993, 9, 14)),
    ("David Chen", date(1987, 6, 30)),
    ("Nadia Iqbal", date(1993, 9, 14)),
]


def slot_starts(today: date, tz) -> list[datetime]:
    starts = []
    for offset in range(DAYS_AHEAD):
        day = today + timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        t = datetime.combine(day, OPEN, tzinfo=tz)
        end = datetime.combine(day, CLOSE, tzinfo=tz)
        while t + timedelta(minutes=SLOT_MINUTES) <= end:
            starts.append(t)
            t += timedelta(minutes=SLOT_MINUTES)
    return starts


def main() -> None:
    settings = get_settings()
    if settings.app_env == "production":
        sys.exit("Refusing to seed: APP_ENV is production.")

    rng = random.Random(42)
    tz = settings.tz
    now = datetime.now(UTC)

    with SessionLocal() as session:
        truncate_all_tables(session.connection())

        providers = [Provider(name=n, specialty=s) for n, s in PROVIDERS]
        patients = [
            Patient(name=n, dob=d, phone=f"+92300{1000000 + i:07d}")
            for i, (n, d) in enumerate(PATIENTS)
        ]
        session.add_all(providers + patients)
        session.flush()

        slots = [
            Slot(provider_id=p.id, start_at=start, end_at=start + timedelta(minutes=SLOT_MINUTES))
            for start in slot_starts(datetime.now(tz).date(), tz)
            for p in providers
        ]
        session.add_all(slots)
        session.flush()

        future = [s for s in slots if s.start_at > now]
        booked = rng.sample(future, k=int(len(future) * BOOKED_FRACTION))
        session.add_all(
            Appointment(patient_id=rng.choice(patients).id, slot_id=s.id) for s in booked
        )
        session.commit()

    print(
        f"Seeded {len(providers)} providers, {len(patients)} patients, "
        f"{len(slots)} slots ({len(future)} future, {len(booked)} booked)."
    )


if __name__ == "__main__":
    main()
