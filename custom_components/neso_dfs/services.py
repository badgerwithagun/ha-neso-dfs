"""The lookup_dno action: Home Assistant's home location in, a network out."""

from __future__ import annotations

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


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the integration's actions, once per Home Assistant instance."""
    if hass.services.has_service(DOMAIN, SERVICE_LOOKUP_DNO):
        return

    client = DnoLookupClient(async_get_clientsession(hass))

    async def async_lookup_dno(call: ServiceCall) -> ServiceResponse:
        """Resolve the home location to its distribution network operator."""
        try:
            match = await client.async_lookup(hass.config.latitude, hass.config.longitude)
        except DnoLookupError as error:
            raise HomeAssistantError(str(error)) from error
        return match.as_dict()

    hass.services.async_register(
        DOMAIN,
        SERVICE_LOOKUP_DNO,
        async_lookup_dno,
        schema=vol.Schema({}),
        supports_response=SupportsResponse.ONLY,
    )
