"""The lookup_dno action: a postcode or a position in, a network operator out."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.const import ATTR_LATITUDE, ATTR_LONGITUDE
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import ATTR_POSTCODE, DOMAIN, SERVICE_LOOKUP_DNO
from .dno import DnoLookupClient, DnoLookupError

#: Either a postcode on its own, or a latitude and a longitude together.
DNO_LOOKUP_SCHEMA = vol.Any(
    vol.Schema({vol.Required(ATTR_POSTCODE): cv.string}),
    vol.Schema(
        {
            vol.Required(ATTR_LATITUDE): vol.All(
                vol.Coerce(float), vol.Range(min=-90, max=90)
            ),
            vol.Required(ATTR_LONGITUDE): vol.All(
                vol.Coerce(float), vol.Range(min=-180, max=180)
            ),
        }
    ),
)


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the integration's actions, once per Home Assistant instance."""
    if hass.services.has_service(DOMAIN, SERVICE_LOOKUP_DNO):
        return

    client = DnoLookupClient(async_get_clientsession(hass))

    async def async_lookup_dno(call: ServiceCall) -> ServiceResponse:
        """Resolve a postcode or a position to its distribution network operator."""
        try:
            if ATTR_POSTCODE in call.data:
                match = await client.async_lookup_postcode(call.data[ATTR_POSTCODE])
            else:
                match = await client.async_lookup_position(
                    call.data[ATTR_LATITUDE], call.data[ATTR_LONGITUDE]
                )
        except DnoLookupError as error:
            raise HomeAssistantError(str(error)) from error
        return match.as_dict()

    hass.services.async_register(
        DOMAIN,
        SERVICE_LOOKUP_DNO,
        async_lookup_dno,
        schema=DNO_LOOKUP_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
