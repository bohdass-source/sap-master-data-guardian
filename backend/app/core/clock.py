"""Time helpers. Everything is stored in UTC; the UI shows Europe/Berlin."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")


def utcnow() -> datetime:
    return datetime.now(UTC)


def today_berlin() -> date:
    return datetime.now(BERLIN).date()


def format_berlin(value: datetime) -> str:
    return value.astimezone(BERLIN).strftime("%d.%m.%Y %H:%M")


def format_date(value: date) -> str:
    return value.strftime("%d.%m.%Y")
