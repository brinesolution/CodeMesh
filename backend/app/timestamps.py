"""SQLite stores times as UTC without saying so. These helpers say so at the API boundary."""

from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator


def as_utc(value: datetime) -> datetime:
    """The same moment, marked as UTC. A value without a timezone is a stored UTC time."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def as_stored(value: datetime) -> datetime:
    """The same moment in the form the database holds."""
    return as_utc(value).replace(tzinfo=None)


# For API models: without the marker a browser reads the time as its own local time.
UtcDatetime = Annotated[datetime, AfterValidator(as_utc)]
