from datetime import datetime
from zoneinfo import ZoneInfo

from clinic_agent.speech import spoken_date, spoken_datetime

TZ = ZoneInfo("America/New_York")


def test_on_the_hour_omits_minutes():
    assert (
        spoken_datetime(datetime(2026, 12, 2, 13, 0, tzinfo=TZ)) == "Wednesday 2 December at 1 PM"
    )


def test_half_past_keeps_minutes():
    assert (
        spoken_datetime(datetime(2026, 12, 2, 9, 30, tzinfo=TZ))
        == "Wednesday 2 December at 9:30 AM"
    )


def test_noon_is_12_pm():
    assert spoken_datetime(datetime(2026, 12, 4, 12, 0, tzinfo=TZ)) == "Friday 4 December at 12 PM"


def test_spoken_date():
    assert spoken_date(datetime(2026, 12, 7, tzinfo=TZ).date()) == "Monday 7 December"
