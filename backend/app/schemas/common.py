"""Reusable validated field types."""

from __future__ import annotations

import re
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any

from pydantic import AfterValidator, BeforeValidator

_TIME_12H = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*([AaPp][Mm])\s*$")
_PHONE = re.compile(r"^\+?[0-9 ()\-.]{6,30}$")


def empty_to_none(value: Any) -> Any:
    if isinstance(value, str) and value.strip() in {"", "N/A", "n/a"}:
        return None
    return value


def parse_time(value: Any) -> Any:
    """Accept ``14:00``, ``14:00:00`` and ``02:00 PM``."""
    value = empty_to_none(value)
    if isinstance(value, str):
        match = _TIME_12H.match(value)
        if match:
            hour, minute, meridiem = int(match.group(1)), int(match.group(2)), match.group(3).upper()
            if not 1 <= hour <= 12:
                raise ValueError("Invalid hour")
            hour = hour % 12 + (12 if meridiem == "PM" else 0)
            return time(hour, minute)
    return value


def quantize_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def validate_phone(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not _PHONE.match(value) or sum(c.isdigit() for c in value) < 6:
        raise ValueError("Invalid phone number")
    return value


def reject_ciphertext(value: str | None) -> str | None:
    if value is not None and value.startswith("enc:"):
        raise ValueError("Invalid value")
    return value


def validate_birth_date(value: date | None) -> date | None:
    if value is None:
        return None
    today = date.today()
    if value >= today or value.year < 1900:
        raise ValueError("Date of birth must be in the past")
    return value


def validate_http_url(value: str | None) -> str | None:
    value = empty_to_none(value)
    if value is None:
        return None
    value = value.strip()
    if not re.match(r"^https?://[^\s<>\"']+$", value, re.IGNORECASE):
        raise ValueError("Must be an http(s) URL")
    return value


OptionalStr = Annotated[str | None, BeforeValidator(empty_to_none)]
OptionalDate = Annotated[date | None, BeforeValidator(empty_to_none)]
OptionalTime = Annotated[time | None, BeforeValidator(parse_time)]
Money = Annotated[Decimal, AfterValidator(quantize_money)]
Phone = Annotated[str | None, BeforeValidator(empty_to_none), AfterValidator(validate_phone)]
HttpUrl = Annotated[str | None, BeforeValidator(validate_http_url)]


def utc_iso(dt: datetime) -> str:
    return dt.isoformat()
