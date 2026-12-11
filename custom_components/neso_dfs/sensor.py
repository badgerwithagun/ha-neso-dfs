"""The next accepted DFS window for a unit."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import NesoDfsConfigEntry
from .entity import NesoDfsEntity
from .summary import direction_word, summarise_window

NEXT_WINDOW = SensorEntityDescription(
    key="next_window",
    translation_key="next_window",
    device_class=SensorDeviceClass.TIMESTAMP,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NesoDfsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the next-window sensor."""
    async_add_entities([NextWindowSensor(entry.runtime_data, NEXT_WINDOW)])


class NextWindowSensor(NesoDfsEntity, SensorEntity):
    """Report when the next accepted window starts, and what it pays."""

    @property
    def native_value(self) -> Any:
        """Return the start of the window in progress or next to come."""
        window = self.coordinator.data.next_window(dt_util.utcnow())
        return window.start if window else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the detail an automation or dashboard needs."""
        data = self.coordinator.data
        now = dt_util.utcnow()
        window = data.next_window(now)
        deadline = data.next_bid_deadline(now)

        attributes: dict[str, Any] = {
            "unit_id": self.coordinator.unit_id,
            "zone": self.coordinator.zone,
            "window_count": len(data.windows),
            "requirement_open": bool(data.requirements),
            "next_bid_deadline": deadline,
            "last_polled": data.last_polled,
        }

        if window is None:
            return attributes

        attributes |= {
            "delivery_date": window.delivery_date.isoformat(),
            "event_id": window.event_id,
            "direction": window.direction,
            "action": direction_word(window.direction),
            "end": window.end,
            "duration_minutes": int((window.end - window.start).total_seconds() // 60),
            "minimum_price_pence_per_kwh": round(window.minimum_price_pence_per_kwh, 3),
            "maximum_price_pence_per_kwh": round(window.maximum_price_pence_per_kwh, 3),
            "summary": summarise_window(window),
        }
        if window.comparison_unit_id:
            attributes |= {
                "comparison_unit_id": window.comparison_unit_id,
                "comparison_minimum_price_pence_per_kwh": (
                    window.comparison_minimum_price_pence_per_kwh
                ),
                "comparison_maximum_price_pence_per_kwh": (
                    window.comparison_maximum_price_pence_per_kwh
                ),
            }
        return attributes
