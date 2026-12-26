from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator


def as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def as_stored(value: datetime) -> datetime:
    return as_utc(value).replace(tzinfo=None)


UtcDatetime = Annotated[datetime, AfterValidator(as_utc)]
