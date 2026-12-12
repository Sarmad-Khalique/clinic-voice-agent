"""Composition root: builds services from the request's session and settings."""

from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends
from sqlalchemy.orm import Session

from clinic_api.config import Settings, get_settings
from clinic_api.db import get_session
from clinic_api.services import (
    BookingService,
    CallService,
    MessageService,
    PatientService,
    ProviderService,
    ReportService,
    SlotService,
)

SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def _clinic_tz(settings: SettingsDep) -> ZoneInfo:
    return settings.tz


def _patient_service(session: SessionDep, settings: SettingsDep) -> PatientService:
    return PatientService(session, name_match_threshold=settings.name_match_threshold)


def _provider_service(session: SessionDep) -> ProviderService:
    return ProviderService(session)


def _slot_service(session: SessionDep, settings: SettingsDep) -> SlotService:
    return SlotService(session, tz=settings.tz, max_results=settings.max_slots_returned)


def _booking_service(session: SessionDep) -> BookingService:
    return BookingService(session)


def _call_service(session: SessionDep) -> CallService:
    return CallService(session)


def _message_service(session: SessionDep) -> MessageService:
    return MessageService(session)


def _report_service(session: SessionDep) -> ReportService:
    return ReportService(session)


ClinicTz = Annotated[ZoneInfo, Depends(_clinic_tz)]
Patients = Annotated[PatientService, Depends(_patient_service)]
Providers = Annotated[ProviderService, Depends(_provider_service)]
Slots = Annotated[SlotService, Depends(_slot_service)]
Bookings = Annotated[BookingService, Depends(_booking_service)]
Calls = Annotated[CallService, Depends(_call_service)]
Messages = Annotated[MessageService, Depends(_message_service)]
Reports = Annotated[ReportService, Depends(_report_service)]
