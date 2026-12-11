"""Value objects describing NESO Demand Flexibility Service data."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


class NesoDataError(Exception):
    """Raised when a NESO record cannot be understood.

    NESO renames columns and changes formats between data years, so a record
    that no longer matches expectations is reported rather than skipped.
    """


@dataclass(frozen=True, slots=True)
class HalfHour:
    """A single accepted or rejected half-hourly bid row."""

    delivery_date: date
    event_id: str
    event_type: str
    unit_id: str
    zone: int
    start: datetime
    end: datetime
    price_pence_per_kwh: float
    procured_megawatts: float
    status: str
    service_requirement_type: str


@dataclass(frozen=True, slots=True)
class DfsWindow:
    """Contiguous accepted half-hours for one unit, event and direction."""

    delivery_date: date
    event_id: str
    direction: str
    unit_id: str
    start: datetime
    end: datetime
    minimum_price_pence_per_kwh: float
    maximum_price_pence_per_kwh: float
    comparison_unit_id: str | None = None
    comparison_minimum_price_pence_per_kwh: float | None = None
    comparison_maximum_price_pence_per_kwh: float | None = None
    half_hours: tuple[HalfHour, ...] = ()

    @property
    def identity(self) -> str:
        """Identify the window independently of how far it currently extends.

        The alerter stores this against the end it last announced, so a window
        a later poll has lengthened is recognised as the same one.
        """
        return "|".join(
            (
                self.unit_id,
                self.delivery_date.isoformat(),
                self.event_id,
                self.direction,
                self.start.isoformat(),
            )
        )

    def contains(self, moment: datetime) -> bool:
        """Return whether ``moment`` falls inside the window."""
        return self.start <= moment < self.end

    def price_at(self, moment: datetime) -> float | None:
        """Return the price of the half-hour ``moment`` falls in, if any.

        A window's price changes every half-hour, so the rate being earned now
        is not the window's minimum or maximum.
        """
        return next(
            (
                half_hour.price_pence_per_kwh
                for half_hour in self.half_hours
                if half_hour.start <= moment < half_hour.end
            ),
            None,
        )

    def boundaries(self) -> tuple[datetime, ...]:
        """Return every moment at which this window's reported state changes."""
        moments = {self.start, self.end}
        for half_hour in self.half_hours:
            moments.update((half_hour.start, half_hour.end))
        return tuple(sorted(moments))


@dataclass(frozen=True, slots=True)
class ServiceRequirement:
    """A requirement NESO issued, giving the bid deadline for an event."""

    delivery_date: date
    event_id: str
    event_type: str
    service_requirement_type: str
    start: datetime
    end: datetime
    bid_deadline: datetime | None
    zonal_caps: dict[int, float] = field(default_factory=dict)
    eligible_participants: tuple[str, ...] = ()

    def cap_for_zone(self, zone: int) -> float:
        """Return the megawatt cap for ``zone``, or 0 when it is not offered."""
        return self.zonal_caps.get(zone, 0.0)

    def allows_participant(self, participant_name: str) -> bool:
        """Return whether ``participant_name`` may bid into this requirement.

        An empty eligibility list is treated as open, because NESO leaves the
        column blank on requirements that are not restricted.
        """
        if not self.eligible_participants:
            return True
        wanted = participant_name.casefold().strip()
        return any(wanted in candidate.casefold() for candidate in self.eligible_participants)
