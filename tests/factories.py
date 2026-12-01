"""Test data builders shared by the API tests."""

from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from clinic_api.config import get_settings
from clinic_api.models import Patient, Provider, Slot

TZ = get_settings().tz


def future_weekday(min_days_ahead: int = 2) -> date:
    """A Mon–Fri clinic-local date at least `min_days_ahead` days from today."""
    d = datetime.now(TZ).date() + timedelta(days=min_days_ahead)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def local_dt(d: date, hhmm: str) -> datetime:
    return datetime.combine(d, time.fromisoformat(hhmm), tzinfo=TZ)


def make_provider(db: Session, name: str = "Dr. Ayesha Malik") -> Provider:
    provider = Provider(name=name, specialty="General practice")
    db.add(provider)
    db.commit()
    return provider


def make_patient(
    db: Session,
    name: str = "Sarah Khan",
    dob: date = date(1992, 3, 3),
    phone: str = "+923001234567",
) -> Patient:
    patient = Patient(name=name, dob=dob, phone=phone)
    db.add(patient)
    db.commit()
    return patient


def make_slot(db: Session, provider: Provider, start: datetime, minutes: int = 30) -> Slot:
    slot = Slot(provider_id=provider.id, start_at=start, end_at=start + timedelta(minutes=minutes))
    db.add(slot)
    db.commit()
    return slot
