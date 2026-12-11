"""Fire one Home Assistant event per new or extended DFS session."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import ALERT_STATE_RETENTION_DAYS, EVENT_NEW_WINDOW
from .model import DfsWindow
from .summary import summarise_window

_LOGGER = logging.getLogger(__name__)

_SESSIONS = "sessions"


@dataclass(frozen=True, slots=True)
class AlertedSession:
    """A session span that has already been alerted on."""

    delivery_date: str
    event_id: str
    direction: str
    start: datetime
    end: datetime

    def is_same_event_as(self, window: DfsWindow) -> bool:
        """Return whether this records the same NESO event as ``window``."""
        return (
            self.delivery_date == window.delivery_date.isoformat()
            and self.event_id == window.event_id
            and self.direction == window.direction
        )

    def overlaps(self, window: DfsWindow) -> bool:
        """Return whether this span and ``window`` share any time."""
        return self.start < window.end and self.end > window.start

    def covers(self, window: DfsWindow) -> bool:
        """Return whether ``window`` falls entirely within this span."""
        return self.start <= window.start and self.end >= window.end

    def as_stored(self) -> dict[str, str]:
        """Return the span in its stored form."""
        return {
            "delivery_date": self.delivery_date,
            "event_id": self.event_id,
            "direction": self.direction,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
        }

    @classmethod
    def of(cls, window: DfsWindow) -> AlertedSession:
        """Return the span ``window`` currently occupies."""
        return cls(
            delivery_date=window.delivery_date.isoformat(),
            event_id=window.event_id,
            direction=window.direction,
            start=window.start,
            end=window.end,
        )


class WindowAlerter:
    """Remember which sessions have been alerted on, across restarts.

    Sessions are matched by overlap rather than by start time, so a poll that
    adds a half-hour to either end of a known session reports an extension
    instead of a second session.
    """

    def __init__(self, hass: HomeAssistant, store: Store[dict[str, Any]]) -> None:
        """Store the collaborators the alerter needs."""
        self._hass = hass
        self._store = store
        self._alerted: list[AlertedSession] = []

    async def async_load(self) -> None:
        """Load the alert state written by earlier runs."""
        stored = await self._store.async_load() or {}
        self._alerted = [
            session
            for session in (_restore(entry) for entry in stored.get(_SESSIONS, []))
            if session is not None
        ]

    async def async_announce(self, windows: Sequence[DfsWindow]) -> list[DfsWindow]:
        """Fire an event for each session not yet alerted on, and return them."""
        announced: list[DfsWindow] = []

        for window in windows:
            overlapping = [
                session
                for session in self._alerted
                if session.is_same_event_as(window) and session.overlaps(window)
            ]
            if any(session.covers(window) for session in overlapping):
                continue

            is_update = bool(overlapping)
            self._alerted = [
                session for session in self._alerted if session not in overlapping
            ]
            self._alerted.append(AlertedSession.of(window))
            announced.append(window)

            _LOGGER.info("New DFS window: %s", summarise_window(window, is_update=is_update))
            self._hass.bus.async_fire(EVENT_NEW_WINDOW, _event_data(window, is_update))

        if announced:
            self._prune()
            await self._store.async_save(
                {_SESSIONS: [session.as_stored() for session in self._alerted]}
            )

        return announced

    def _prune(self) -> None:
        """Drop sessions that ended long enough ago to be irrelevant."""
        cutoff = dt_util.utcnow() - timedelta(days=ALERT_STATE_RETENTION_DAYS)
        self._alerted = [session for session in self._alerted if session.end >= cutoff]


def _restore(entry: Any) -> AlertedSession | None:
    """Return a stored span, or ``None`` when it cannot be read."""
    if not isinstance(entry, dict):
        return None
    start = dt_util.parse_datetime(str(entry.get("start", "")))
    end = dt_util.parse_datetime(str(entry.get("end", "")))
    if start is None or end is None:
        return None
    return AlertedSession(
        delivery_date=str(entry.get("delivery_date", "")),
        event_id=str(entry.get("event_id", "")),
        direction=str(entry.get("direction", "")),
        start=start,
        end=end,
    )


def _event_data(window: DfsWindow, is_update: bool) -> dict[str, Any]:
    """Return the payload fired on the bus for ``window``."""
    return {
        "unit_id": window.unit_id,
        "delivery_date": window.delivery_date.isoformat(),
        "event_id": window.event_id,
        "direction": window.direction,
        "start": window.start.isoformat(),
        "end": window.end.isoformat(),
        "duration_minutes": int((window.end - window.start).total_seconds() // 60),
        "minimum_price_pence_per_kwh": round(window.minimum_price_pence_per_kwh, 3),
        "maximum_price_pence_per_kwh": round(window.maximum_price_pence_per_kwh, 3),
        "comparison_unit_id": window.comparison_unit_id,
        "comparison_minimum_price_pence_per_kwh": (
            window.comparison_minimum_price_pence_per_kwh
        ),
        "comparison_maximum_price_pence_per_kwh": (
            window.comparison_maximum_price_pence_per_kwh
        ),
        "is_update": is_update,
        "summary": summarise_window(window, is_update=is_update),
    }


class AlertStore(Store[dict[str, Any]]):
    """Storage for alerted sessions.

    Version 1 keyed sessions by their start time, which made a session that
    gained an earlier half-hour look like a new one. Version 2 stores whole
    spans and matches them by overlap.
    """

    async def _async_migrate_func(
        self,
        old_major_version: int,
        old_minor_version: int,
        old_data: dict[str, Any],
    ) -> dict[str, Any]:
        """Turn version 1's start-keyed windows into spans."""
        if old_major_version > 1:
            return old_data

        sessions = []
        for identity, entry in (old_data.get("windows") or {}).items():
            parts = str(identity).split("|")
            end = entry.get("end") if isinstance(entry, dict) else None
            if len(parts) != 5 or not isinstance(end, str):
                continue
            _unit_id, delivery_date, event_id, direction, start = parts
            sessions.append(
                {
                    "delivery_date": delivery_date,
                    "event_id": event_id,
                    "direction": direction,
                    "start": start,
                    "end": end,
                }
            )
        return {_SESSIONS: sessions}
