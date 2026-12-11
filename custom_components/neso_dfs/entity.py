"""Shared entity plumbing for the NESO DFS integration."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import NesoDfsCoordinator


class NesoDfsEntity(CoordinatorEntity[NesoDfsCoordinator]):
    """An entity describing one configured DFS unit."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: NesoDfsCoordinator, description: EntityDescription
    ) -> None:
        """Bind the entity to its coordinator and device."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.config_entry.entry_id)},
            entry_type=DeviceEntryType.SERVICE,
            manufacturer="NESO",
            model=f"DFS zone {coordinator.zone}",
            name=f"NESO DFS {coordinator.unit_id}",
            configuration_url="https://www.neso.energy/data-portal/demand-flexibility",
        )


class NesoDfsTimedEntity(NesoDfsEntity):
    """An entity whose state changes with the clock as well as with a poll.

    Sessions start, change price and end between polls, so these entities arm a
    timer for the next moment their state would change.
    """

    _unsubscribe_transition: Any = None

    def transition_moments(self) -> Iterable[datetime]:
        """Return every moment at which this entity's state changes.

        By default, when each known session starts and ends.
        """
        return [
            moment
            for window in self.coordinator.data.windows
            for moment in (window.start, window.end)
        ]

    async def async_added_to_hass(self) -> None:
        """Start watching for the next change of state."""
        await super().async_added_to_hass()
        self._schedule_next_transition()

    async def async_will_remove_from_hass(self) -> None:
        """Stop watching."""
        self._cancel_transition()
        await super().async_will_remove_from_hass()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Re-arm for freshly fetched sessions."""
        self._schedule_next_transition()
        super()._handle_coordinator_update()

    @callback
    def _schedule_next_transition(self) -> None:
        """Arm a timer for the earliest moment still ahead."""
        self._cancel_transition()
        now = dt_util.utcnow()
        ahead = sorted(moment for moment in self.transition_moments() if moment > now)
        if not ahead:
            return
        self._unsubscribe_transition = async_track_point_in_time(
            self.hass, self._handle_transition, ahead[0]
        )

    @callback
    def _handle_transition(self, now: datetime) -> None:
        """Publish the new state and arm the next transition."""
        self._unsubscribe_transition = None
        self._schedule_next_transition()
        self.async_write_ha_state()

    @callback
    def _cancel_transition(self) -> None:
        """Cancel any armed timer."""
        if self._unsubscribe_transition is not None:
            self._unsubscribe_transition()
            self._unsubscribe_transition = None
