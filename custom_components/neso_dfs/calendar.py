"""Upcoming DFS sessions as calendar events."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.calendar import (
    CalendarEntity,
    CalendarEntityDescription,
    CalendarEvent,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import NesoDfsConfigEntry
from .entity import NesoDfsTimedEntity
from .model import DfsWindow
from .summary import direction_word, format_price_range

SESSIONS = CalendarEntityDescription(
    key="sessions",
    translation_key="sessions",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NesoDfsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sessions calendar."""
    async_add_entities([SessionsCalendar(entry.runtime_data, SESSIONS)])


class SessionsCalendar(NesoDfsTimedEntity, CalendarEntity):
    """Show each accepted session as a calendar event.

    How far back events reach is set by the history option, because that is
    what the poller asks NESO for.
    """

    @property
    def event(self) -> CalendarEvent | None:
        """Return the session in progress, or the next one to start."""
        window = self.coordinator.data.next_window(dt_util.utcnow())
        return _as_event(window) if window else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Return the sessions overlapping the requested range."""
        return [
            _as_event(window)
            for window in self.coordinator.data.windows
            if window.start < end_date and window.end > start_date
        ]


def _as_event(window: DfsWindow) -> CalendarEvent:
    """Return ``window`` as a calendar event."""
    prices = format_price_range(
        window.minimum_price_pence_per_kwh, window.maximum_price_pence_per_kwh
    )
    description = [
        f"Expected return {prices} for every kWh you {direction_word(window.direction)}.",
        f"Unit {window.unit_id}, NESO event {window.event_id}.",
    ]
    if window.comparison_unit_id:
        comparison = format_price_range(
            window.comparison_minimum_price_pence_per_kwh or 0,
            window.comparison_maximum_price_pence_per_kwh or 0,
        )
        description.append(f"{window.comparison_unit_id} was accepted at {comparison}.")

    return CalendarEvent(
        start=window.start,
        end=window.end,
        summary=f"DFS {direction_word(window.direction)} — {prices}",
        description=" ".join(description),
        uid=window.identity,
    )
