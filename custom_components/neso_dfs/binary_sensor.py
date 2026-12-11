"""Whether an accepted DFS window is running right now."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.util import dt as dt_util

from . import NesoDfsConfigEntry
from .entity import NesoDfsEntity
from .summary import direction_word

WINDOW_ACTIVE = BinarySensorEntityDescription(
    key="window_active",
    translation_key="window_active",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NesoDfsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the window-active binary sensor."""
    async_add_entities([WindowActiveBinarySensor(entry.runtime_data, WINDOW_ACTIVE)])


class WindowActiveBinarySensor(NesoDfsEntity, BinarySensorEntity):
    """Turn on for the duration of an accepted window.

    The state changes on window boundaries rather than on a poll, so the entity
    arms a timer for the next boundary it knows about.
    """

    _unsubscribe_transition: Any = None

    @property
    def is_on(self) -> bool:
        """Return whether a window is in progress."""
        return self.coordinator.data.active_window(dt_util.utcnow()) is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the running window's detail, when one is running."""
        window = self.coordinator.data.active_window(dt_util.utcnow())
        if window is None:
            return {}
        return {
            "unit_id": window.unit_id,
            "event_id": window.event_id,
            "direction": window.direction,
            "action": direction_word(window.direction),
            "start": window.start,
            "end": window.end,
            "minimum_price_pence_per_kwh": round(window.minimum_price_pence_per_kwh, 3),
            "maximum_price_pence_per_kwh": round(window.maximum_price_pence_per_kwh, 3),
        }

    async def async_added_to_hass(self) -> None:
        """Start watching for the next window boundary."""
        await super().async_added_to_hass()
        self._schedule_next_transition()

    async def async_will_remove_from_hass(self) -> None:
        """Stop watching for window boundaries."""
        self._cancel_transition()
        await super().async_will_remove_from_hass()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Re-arm the boundary timer for freshly fetched windows."""
        self._schedule_next_transition()
        super()._handle_coordinator_update()

    @callback
    def _schedule_next_transition(self) -> None:
        """Arm a timer for the earliest window boundary still ahead."""
        self._cancel_transition()
        now = dt_util.utcnow()
        boundaries = sorted(
            boundary
            for window in self.coordinator.data.windows
            for boundary in (window.start, window.end)
            if boundary > now
        )
        if not boundaries:
            return
        self._unsubscribe_transition = async_track_point_in_time(
            self.hass, self._handle_transition, boundaries[0]
        )

    @callback
    def _handle_transition(self, now: datetime) -> None:
        """Publish the new state at a window boundary and arm the next."""
        self._unsubscribe_transition = None
        self._schedule_next_transition()
        self.async_write_ha_state()

    @callback
    def _cancel_transition(self) -> None:
        """Cancel any armed boundary timer."""
        if self._unsubscribe_transition is not None:
            self._unsubscribe_transition()
            self._unsubscribe_transition = None
