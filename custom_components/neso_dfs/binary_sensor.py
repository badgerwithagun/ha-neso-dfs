"""Whether an accepted DFS session is running right now."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import NesoDfsConfigEntry
from .entity import NesoDfsTimedEntity
from .summary import direction_word

SESSION_IN_PROGRESS = BinarySensorEntityDescription(
    key="session_in_progress",
    translation_key="session_in_progress",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NesoDfsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the session-in-progress binary sensor."""
    async_add_entities(
        [SessionInProgressBinarySensor(entry.runtime_data, SESSION_IN_PROGRESS)]
    )


class SessionInProgressBinarySensor(NesoDfsTimedEntity, BinarySensorEntity):
    """Turn on for the duration of an accepted session."""

    @property
    def is_on(self) -> bool:
        """Return whether a session is in progress."""
        return self.coordinator.data.active_window(dt_util.utcnow()) is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the running session's detail, when one is running."""
        now = dt_util.utcnow()
        window = self.coordinator.data.active_window(now)
        if window is None:
            return {}
        return {
            "unit_id": window.unit_id,
            "event_id": window.event_id,
            "direction": window.direction,
            "action": direction_word(window.direction),
            "start": window.start,
            "end": window.end,
            "rate_pence_per_kwh": window.price_at(now),
            "minimum_price_pence_per_kwh": round(window.minimum_price_pence_per_kwh, 3),
            "maximum_price_pence_per_kwh": round(window.maximum_price_pence_per_kwh, 3),
        }
