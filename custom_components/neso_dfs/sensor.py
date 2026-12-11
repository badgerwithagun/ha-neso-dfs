"""The next accepted DFS session, and what it is paying right now."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import NesoDfsConfigEntry
from .entity import NesoDfsTimedEntity
from .summary import direction_word, summarise_window

PENCE_PER_KWH = "p/kWh"

NEXT_SESSION = SensorEntityDescription(
    key="next_session",
    translation_key="next_session",
    device_class=SensorDeviceClass.TIMESTAMP,
)

CURRENT_RATE = SensorEntityDescription(
    key="current_rate",
    translation_key="current_rate",
    native_unit_of_measurement=PENCE_PER_KWH,
    state_class=SensorStateClass.MEASUREMENT,
    suggested_display_precision=1,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NesoDfsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the session sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            NextSessionSensor(coordinator, NEXT_SESSION),
            CurrentRateSensor(coordinator, CURRENT_RATE),
        ]
    )


class NextSessionSensor(NesoDfsTimedEntity, SensorEntity):
    """Report when the next accepted session starts, and what it pays.

    The sensor moves on to the following session the moment one ends, rather
    than waiting for the next poll, which may be a day away.
    """

    def transition_moments(self) -> Iterable[datetime]:
        """Return every session boundary and every bid deadline ahead."""
        data = self.coordinator.data
        return [
            *super().transition_moments(),
            *(
                requirement.bid_deadline
                for requirement in data.requirements
                if requirement.bid_deadline is not None
            ),
        ]

    @property
    def native_value(self) -> Any:
        """Return the start of the session in progress or next to come."""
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
            "session_count": len(data.windows),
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


class CurrentRateSensor(NesoDfsTimedEntity, SensorEntity):
    """Report what the session in progress is paying for this half-hour.

    A session's price changes every half-hour, so this is not the session's
    minimum or maximum. It is unknown when no session is running.
    """

    def transition_moments(self) -> Iterable[datetime]:
        """Return every half-hour boundary of every known session."""
        return [
            moment
            for window in self.coordinator.data.windows
            for moment in window.boundaries()
        ]

    @property
    def native_value(self) -> float | None:
        """Return the rate being earned now, in pence per kWh."""
        now = dt_util.utcnow()
        window = self.coordinator.data.active_window(now)
        return window.price_at(now) if window else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what is being paid for, when a session is running."""
        now = dt_util.utcnow()
        window = self.coordinator.data.active_window(now)
        if window is None:
            return {}
        return {
            "direction": window.direction,
            "action": direction_word(window.direction),
            "event_id": window.event_id,
            "session_end": window.end,
        }
