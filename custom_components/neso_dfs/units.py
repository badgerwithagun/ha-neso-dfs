"""The DFS units NESO has published, used to offer real choices at setup.

A unit id looks like ``HILD-10-Z10``, but the middle number is the provider's
own index, not the zone: ``AXLE-01-Z10`` and ``INFI-14-Z10`` also sit in zone
10. A unit therefore has to be discovered from the data, never constructed.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from .parsing import parse_float, required


@dataclass(frozen=True, slots=True)
class DfsUnit:
    """One registered participant's unit in one zone."""

    participant: str
    unit_id: str
    zone: int

    @property
    def label(self) -> str:
        """Return the unit as it should read in a dropdown."""
        return f"{self.participant} ({self.unit_id})"


def parse_unit(record: dict[str, Any]) -> DfsUnit:
    """Return a distinct participant/unit/zone row as a :class:`DfsUnit`."""
    return DfsUnit(
        participant=required(record, "Registered DFS Participant"),
        unit_id=required(record, "DFS Unit ID"),
        zone=int(parse_float(record, "Zone")),
    )


def zones_of(units: Iterable[DfsUnit]) -> list[int]:
    """Return the zones that have at least one unit, in order."""
    return sorted({unit.zone for unit in units})


def units_in_zone(units: Iterable[DfsUnit], zone: int) -> list[DfsUnit]:
    """Return the units in ``zone``, ordered by participant name."""
    return sorted(
        (unit for unit in units if unit.zone == zone),
        key=lambda unit: unit.participant.casefold(),
    )


def unit_by_id(units: Sequence[DfsUnit], unit_id: str) -> DfsUnit | None:
    """Return the unit with ``unit_id``, if it is in the catalogue."""
    return next((unit for unit in units if unit.unit_id == unit_id), None)
