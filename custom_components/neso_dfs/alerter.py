"""Fire one Home Assistant event per new or extended DFS window."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import ALERT_STATE_RETENTION_DAYS, EVENT_NEW_WINDOW
from .model import DfsWindow
from .summary import summarise_window

_LOGGER = logging.getLogger(__name__)

_WINDOWS = "windows"
_END = "end"


class WindowAlerter:
    """Remember which windows have been alerted on, across restarts."""

    def __init__(self, hass: HomeAssistant, store: Store[dict[str, Any]]) -> None:
        """Store the collaborators the alerter needs."""
        self._hass = hass
        self._store = store
        self._alerted: dict[str, str] = {}

    async def async_load(self) -> None:
        """Load the alert state written by earlier runs."""
        stored = await self._store.async_load() or {}
        windows = stored.get(_WINDOWS, {})
        self._alerted = {
            identity: entry[_END]
            for identity, entry in windows.items()
            if isinstance(entry, dict) and isinstance(entry.get(_END), str)
        }

    async def async_announce(self, windows: Sequence[DfsWindow]) -> list[DfsWindow]:
        """Fire an event for each window not yet alerted on, and return them.

        A window whose end has moved later than the one already alerted on is
        announced again as an update.
        """
        announced: list[DfsWindow] = []

        for window in windows:
            previous_end = self._alerted.get(window.identity)
            end = window.end.isoformat()
            if previous_end == end:
                continue
            is_update = previous_end is not None
            if is_update and previous_end is not None and previous_end > end:
                continue

            self._alerted[window.identity] = end
            announced.append(window)
            _LOGGER.info("New DFS window: %s", summarise_window(window, is_update=is_update))
            self._hass.bus.async_fire(EVENT_NEW_WINDOW, _event_data(window, is_update))

        if announced:
            self._prune()
            await self._store.async_save(
                {_WINDOWS: {identity: {_END: end} for identity, end in self._alerted.items()}}
            )

        return announced

    def _prune(self) -> None:
        """Drop windows that ended long enough ago to be irrelevant."""
        cutoff = dt_util.utcnow() - timedelta(days=ALERT_STATE_RETENTION_DAYS)
        self._alerted = {
            identity: end
            for identity, end in self._alerted.items()
            if _parsed_or_now(end) >= cutoff
        }


def _parsed_or_now(end: str) -> Any:
    """Return ``end`` as a datetime, treating unparsable values as current."""
    return dt_util.parse_datetime(end) or dt_util.utcnow()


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
