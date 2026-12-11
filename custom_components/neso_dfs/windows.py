"""Merge accepted half-hourly bids into the windows a household can act on."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence

from .const import REQUIREMENT_TYPE_LIVE, STATUS_ACCEPTED
from .model import DfsWindow, HalfHour


def accepted_live(half_hours: Iterable[HalfHour], unit_id: str) -> list[HalfHour]:
    """Return the accepted, live half-hours belonging to ``unit_id``."""
    wanted = unit_id.casefold()
    return [
        half_hour
        for half_hour in half_hours
        if half_hour.unit_id.casefold() == wanted
        and half_hour.status.casefold() == STATUS_ACCEPTED.casefold()
        and half_hour.service_requirement_type.casefold() == REQUIREMENT_TYPE_LIVE.casefold()
    ]


def build_windows(
    half_hours: Sequence[HalfHour],
    unit_id: str,
    comparison_unit_id: str | None = None,
) -> list[DfsWindow]:
    """Return the contiguous accepted windows for ``unit_id``.

    Half-hours are grouped by delivery date, event and direction, then runs of
    adjacent half-hours become one window. A gap starts a new window.
    """
    comparison = accepted_live(half_hours, comparison_unit_id) if comparison_unit_id else []

    grouped: dict[tuple[object, ...], list[HalfHour]] = defaultdict(list)
    for half_hour in accepted_live(half_hours, unit_id):
        grouped[(half_hour.delivery_date, half_hour.event_id, half_hour.event_type)].append(
            half_hour
        )

    windows: list[DfsWindow] = []
    for (delivery_date, event_id, event_type), group in grouped.items():
        for run in _contiguous_runs(group):
            prices = [half_hour.price_pence_per_kwh for half_hour in run]
            start, end = run[0].start, run[-1].end
            comparison_prices = [
                half_hour.price_pence_per_kwh
                for half_hour in comparison
                if half_hour.start < end and half_hour.end > start
            ]
            windows.append(
                DfsWindow(
                    delivery_date=delivery_date,
                    event_id=event_id,
                    direction=event_type,
                    unit_id=run[0].unit_id,
                    start=start,
                    end=end,
                    minimum_price_pence_per_kwh=min(prices),
                    maximum_price_pence_per_kwh=max(prices),
                    comparison_unit_id=comparison_unit_id if comparison_prices else None,
                    comparison_minimum_price_pence_per_kwh=(
                        min(comparison_prices) if comparison_prices else None
                    ),
                    comparison_maximum_price_pence_per_kwh=(
                        max(comparison_prices) if comparison_prices else None
                    ),
                    half_hours=tuple(run),
                )
            )

    return sorted(windows, key=lambda window: (window.start, window.end, window.direction))


def _contiguous_runs(group: Sequence[HalfHour]) -> list[list[HalfHour]]:
    """Split half-hours of one event into runs that touch end to end."""
    unique = {half_hour.start: half_hour for half_hour in group}
    ordered = [unique[start] for start in sorted(unique)]

    runs: list[list[HalfHour]] = []
    for half_hour in ordered:
        if runs and runs[-1][-1].end == half_hour.start:
            runs[-1].append(half_hour)
        else:
            runs.append([half_hour])
    return runs
