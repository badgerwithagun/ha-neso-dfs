"""The NESO Demand Flexibility Service integration."""

from __future__ import annotations

import logging
from datetime import datetime

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change

from .alerter import AlertStore, WindowAlerter
from .api import NesoDataPortalClient
from .const import (
    CONF_UNIT_ID,
    POLL_TIMES,
    STORAGE_KEY_TEMPLATE,
    STORAGE_VERSION,
)
from .coordinator import NesoDfsCoordinator
from .parsing import GRID_ZONE
from .services import async_register_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.CALENDAR,
    Platform.SENSOR,
]

type NesoDfsConfigEntry = ConfigEntry[NesoDfsCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: NesoDfsConfigEntry) -> bool:
    """Set up a DFS unit from a config entry."""
    _LOGGER.debug(
        "Setting up NESO DFS entry %s (unit %s)",
        entry.entry_id,
        entry.data.get(CONF_UNIT_ID, "unknown"),
    )
    store = AlertStore(
        hass, STORAGE_VERSION, STORAGE_KEY_TEMPLATE.format(entry_id=entry.entry_id)
    )
    alerter = WindowAlerter(hass, store)
    await alerter.async_load()

    coordinator = NesoDfsCoordinator(
        hass,
        entry,
        NesoDataPortalClient(async_get_clientsession(hass)),
        alerter,
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    entry.async_on_unload(
        async_track_time_change(
            hass,
            _scheduled_refresh(coordinator),
            minute=sorted({minute for _, minute in POLL_TIMES}),
            second=0,
        )
    )
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    async_register_services(hass)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _LOGGER.info(
        "NESO DFS ready for %s (zone %s, unit %s)",
        coordinator.participant_name,
        coordinator.zone,
        coordinator.unit_id,
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NesoDfsConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    unit_id = entry.data.get(CONF_UNIT_ID, "unknown")
    if unloaded:
        _LOGGER.info("Unloaded NESO DFS for unit %s (entry %s)", unit_id, entry.entry_id)
    else:
        _LOGGER.warning(
            "Could not unload NESO DFS for unit %s (entry %s)", unit_id, entry.entry_id
        )
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Delete the alert state kept for an entry the user has removed."""
    store = AlertStore(
        hass, STORAGE_VERSION, STORAGE_KEY_TEMPLATE.format(entry_id=entry.entry_id)
    )
    await store.async_remove()
    _LOGGER.info(
        "Removed NESO DFS for unit %s (entry %s); deleted its alert state",
        entry.data.get(CONF_UNIT_ID, "unknown"),
        entry.entry_id,
    )


def _scheduled_refresh(coordinator: NesoDfsCoordinator):
    """Return a callback that refreshes only at the configured poll times."""

    async def _refresh(now: datetime) -> None:
        local = now.astimezone(GRID_ZONE)
        if (local.hour, local.minute) not in POLL_TIMES:
            return
        _LOGGER.debug("Scheduled NESO poll at %s", local.isoformat())
        await coordinator.async_refresh()

    return _refresh


async def _async_reload_entry(hass: HomeAssistant, entry: NesoDfsConfigEntry) -> None:
    """Reload the entry when its options change."""
    _LOGGER.debug(
        "Options changed for NESO DFS unit %s (entry %s); reloading",
        entry.data.get(CONF_UNIT_ID, "unknown"),
        entry.entry_id,
    )
    await hass.config_entries.async_reload(entry.entry_id)
