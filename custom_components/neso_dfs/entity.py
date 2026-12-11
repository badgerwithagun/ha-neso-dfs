"""Shared entity plumbing for the NESO DFS integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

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
