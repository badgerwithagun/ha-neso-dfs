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
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NesoDfsConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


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
    await hass.config_entries.async_reload(entry.entry_id)
