"""Turn NESO data portal records into value objects.

Every column in the datastore comes back as a string, and NESO has changed both
column formats and resource ids between data years. Each helper therefore names
the field it failed on so a format change surfaces as a loud error rather than
as a silently empty alert.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .const import GRID_TIME_ZONE
from .model import HalfHour, NesoDataError, ServiceRequirement

_LOGGER = logging.getLogger(__name__)

GRID_ZONE = ZoneInfo(GRID_TIME_ZONE)

_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y")
_TIME_FORMATS = ("%H:%M", "%H:%M:%S")

#: ``DFS Submission Time_Local`` switched from slashes to hyphens in December
#: 2026, so both separators are accepted.
_SUBMISSION_TIME_FORMATS = ("%d/%m/%Y %H:%M", "%d-%m-%Y %H:%M", "%Y-%m-%d %H:%M")

_UNIT_ID_PATTERN = re.compile(r"^(?P<prefix>[A-Z0-9]+)-(?P<index>\d+)-Z(?P<zone>\d+)$")
_ZONAL_CAP_PATTERN = re.compile(r"Z(?P<zone>\d+)\s*:\s*(?P<cap>-?[\d.]+)")


def required(record: dict[str, Any], field_name: str) -> str:
    """Return a non-empty field from ``record``."""
    if field_name not in record:
        raise NesoDataError(
            f"NESO record is missing the {field_name!r} column; "
            f"columns present: {sorted(record)}"
        )
    value = record[field_name]
    if value is None or str(value).strip() == "":
        raise NesoDataError(f"NESO record has an empty {field_name!r} column")
    return str(value).strip()


def optional(record: dict[str, Any], field_name: str) -> str | None:
    """Return a field from ``record``, or ``None`` when absent or empty."""
    value = record.get(field_name)
    if value is None or str(value).strip() == "":
        return None
    return str(value).strip()


def parse_float(record: dict[str, Any], field_name: str) -> float:
    """Return a numeric field that the API delivers as a string."""
    raw = required(record, field_name)
    try:
        return float(raw)
    except ValueError as error:
        raise NesoDataError(f"{field_name!r} is not a number: {raw!r}") from error


def parse_date(record: dict[str, Any], field_name: str) -> date:
    """Return a date field, accepting ISO and UK day-first formats."""
    raw = required(record, field_name)
    candidate = raw.split("T")[0].split(" ")[0]
    for date_format in _DATE_FORMATS:
        try:
            return datetime.strptime(candidate, date_format).date()
        except ValueError:
            continue
    raise NesoDataError(f"{field_name!r} is not a recognised date: {raw!r}")


def parse_time(record: dict[str, Any], field_name: str) -> time:
    """Return a half-hour boundary expressed as a local clock time."""
    raw = required(record, field_name)
    candidate = raw.split("T")[-1] if "T" in raw else raw
    for time_format in _TIME_FORMATS:
        try:
            return datetime.strptime(candidate, time_format).time()
        except ValueError:
            continue
    raise NesoDataError(f"{field_name!r} is not a recognised time: {raw!r}")


def parse_submission_time(raw: str) -> datetime:
    """Return the bid deadline, accepting every format NESO has published."""
    for submission_format in _SUBMISSION_TIME_FORMATS:
        try:
            parsed = datetime.strptime(raw, submission_format)
        except ValueError:
            continue
        return parsed.replace(tzinfo=GRID_ZONE)
    raise NesoDataError(f"Bid deadline is not a recognised timestamp: {raw!r}")


def zone_of_unit(unit_id: str) -> int:
    """Return the DFS zone a unit id belongs to."""
    match = _UNIT_ID_PATTERN.match(unit_id.strip().upper())
    if match is None:
        raise NesoDataError(
            f"{unit_id!r} is not a DFS unit id of the form PREFIX-NN-Zn, e.g. HILD-10-Z10"
        )
    return int(match.group("zone"))


def is_unit_id(candidate: str) -> bool:
    """Return whether ``candidate`` looks like a DFS unit id."""
    return _UNIT_ID_PATTERN.match(candidate.strip().upper()) is not None


def parse_zonal_caps(raw: str | None) -> dict[int, float]:
    """Return the per-zone megawatt caps from a ``Zonal Cap`` field.

    The field holds entries such as ``Z1:500, Z10:500``.
    """
    if raw is None:
        return {}
    caps = {
        int(match.group("zone")): float(match.group("cap"))
        for match in _ZONAL_CAP_PATTERN.finditer(raw)
    }
    if not caps and raw.strip():
        raise NesoDataError(f"'Zonal Cap' is not a recognised cap list: {raw!r}")
    return caps


def _local_span(delivery_date: date, start: time, end: time) -> tuple[datetime, datetime]:
    """Return the aware start and end of a half-hour on ``delivery_date``.

    A row ending at midnight ends on the following day.
    """
    start_at = datetime.combine(delivery_date, start, tzinfo=GRID_ZONE)
    end_at = datetime.combine(delivery_date, end, tzinfo=GRID_ZONE)
    if end_at <= start_at:
        end_at = datetime.combine(delivery_date + timedelta(days=1), end, tzinfo=GRID_ZONE)
    return start_at, end_at


def parse_half_hour(record: dict[str, Any]) -> HalfHour:
    """Return a utilisation report row as a :class:`HalfHour`."""
    delivery_date = parse_date(record, "Delivery Date")
    start, end = _local_span(
        delivery_date,
        parse_time(record, "From_Local"),
        parse_time(record, "To_Local"),
    )
    return HalfHour(
        delivery_date=delivery_date,
        event_id=required(record, "Event ID"),
        event_type=required(record, "Event Type"),
        unit_id=required(record, "DFS Unit ID"),
        zone=int(parse_float(record, "Zone")),
        start=start,
        end=end,
        price_pence_per_kwh=parse_float(record, "Utilisation Price GBP per MWh") / 10,
        procured_megawatts=parse_float(record, "DFS Procured MW"),
        status=required(record, "Status"),
        service_requirement_type=required(record, "Service Requirement Type"),
    )


def parse_service_requirement(record: dict[str, Any]) -> ServiceRequirement:
    """Return a service requirement row as a :class:`ServiceRequirement`."""
    delivery_date = parse_date(record, "Delivery Date")
    start, end = _local_span(
        delivery_date,
        parse_time(record, "From_Local"),
        parse_time(record, "To_Local"),
    )
    submission_time = optional(record, "DFS Submission Time_Local")
    participants = optional(record, "Participant Bids Eligible")
    return ServiceRequirement(
        delivery_date=delivery_date,
        event_id=required(record, "Event ID"),
        event_type=required(record, "Event Type"),
        service_requirement_type=required(record, "Service Requirement Type"),
        start=start,
        end=end,
        bid_deadline=parse_submission_time(submission_time) if submission_time else None,
        zonal_caps=parse_zonal_caps(optional(record, "Zonal Cap")),
        eligible_participants=tuple(
            name.strip() for name in participants.split(",") if name.strip()
        )
        if participants
        else (),
    )


def parse_records(
    records: list[dict[str, Any]],
    parser: Any,
    description: str,
) -> list[Any]:
    """Parse every record, tolerating rows that individual columns spoil.

    A rejected bid can leave price columns empty, so single unreadable rows are
    logged and dropped. A wholesale failure means the dataset's shape changed,
    and is raised.
    """
    parsed: list[Any] = []
    errors: list[NesoDataError] = []
    for record in records:
        try:
            parsed.append(parser(record))
        except NesoDataError as error:
            errors.append(error)

    if errors and not parsed:
        raise NesoDataError(
            f"None of the {len(errors)} {description} rows could be read: {errors[0]}"
        )
    if errors:
        _LOGGER.warning(
            "Ignored %d of %d %s rows that could not be read; first problem: %s",
            len(errors),
            len(records),
            description,
            errors[0],
        )
    return parsed
