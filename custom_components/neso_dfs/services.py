"""The lookup_dno action: Home Assistant's home location in, a network out."""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN, SERVICE_LOOKUP_DNO
from .dno import DnoLookupClient, DnoLookupError

_LOGGER = logging.getLogger(__name__)


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the integration's actions, once per Home Assistant instance."""
    if hass.services.has_service(DOMAIN, SERVICE_LOOKUP_DNO):
        return

    client = DnoLookupClient(async_get_clientsession(hass))

    async def async_lookup_dno(call: ServiceCall) -> ServiceResponse:
        """Resolve the home location to its distribution network operator."""
        _LOGGER.debug(
            "Looking up the DNO for latitude %s, longitude %s",
            hass.config.latitude,
            hass.config.longitude,
        )
        try:
            match = await client.async_lookup(hass.config.latitude, hass.config.longitude)
        except DnoLookupError as error:
            _LOGGER.warning("Could not look up the DNO: %s", error)
            raise HomeAssistantError(str(error)) from error
        _LOGGER.debug("Home location is in the %s licence area", match.network.area)
        return match.as_dict()

    hass.services.async_register(
        DOMAIN,
        SERVICE_LOOKUP_DNO,
        async_lookup_dno,
        schema=vol.Schema({}),
        supports_response=SupportsResponse.ONLY,
    )
    _LOGGER.debug("Registered action %s.%s", DOMAIN, SERVICE_LOOKUP_DNO)
