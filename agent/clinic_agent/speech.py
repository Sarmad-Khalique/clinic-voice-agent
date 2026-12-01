"""Turn dates and times into text that sounds natural when read out by TTS."""

from datetime import date, datetime


def spoken_date(day: date) -> str:
    """e.g. 'Wednesday 2 December'."""
    return f"{day:%A} {day.day} {day:%B}"


def spoken_time(moment: datetime) -> str:
    """e.g. '1 PM', '9:30 AM'."""
    hour = moment.hour % 12 or 12
    minutes = f":{moment.minute:02d}" if moment.minute else ""
    return f"{hour}{minutes} {'AM' if moment.hour < 12 else 'PM'}"


def spoken_datetime(moment: datetime) -> str:
    """e.g. 'Wednesday 2 December at 1 PM'."""
    return f"{spoken_date(moment.date())} at {spoken_time(moment)}"
