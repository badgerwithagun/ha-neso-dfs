"""Config and options flows for the NESO DFS integration.

Both flows read the list of units NESO has published so the zone and the
provider can be picked from what actually exists.
"""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .api import NesoApiError, NesoDataPortalClient
from .const import (
    CONF_COMPARISON_UNIT_ID,
    CONF_HISTORY_DAYS,
    CONF_PARTICIPANT_NAME,
    CONF_UNIT_ID,
    CONF_ZONE,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_UNIT_ID,
    DOMAIN,
    MAXIMUM_HISTORY_DAYS,
)
from .model import NesoDataError
from .parsing import parse_records
from .units import DfsUnit, parse_unit, unit_by_id, units_in_zone, zones_of
from .zones import DfsZoneError, async_fetch_zones

_LOGGER = logging.getLogger(__name__)

NONE = "none"


async def async_fetch_catalogue(hass: Any) -> list[DfsUnit]:
    """Return every unit NESO has published, or an empty list if unreadable."""
    client = NesoDataPortalClient(async_get_clientsession(hass))
    try:
        return parse_records(await client.async_fetch_units(), parse_unit, "DFS unit")
    except (NesoApiError, NesoDataError) as error:
        _LOGGER.debug("Could not read the NESO unit list: %s", error)
        return []


async def async_detect_zone(hass: Any) -> int | None:
    """Return the DFS zone covering Home Assistant's home location, if it can be told."""
    try:
        zones = await async_fetch_zones(async_get_clientsession(hass))
        return zones.zone_at(hass.config.latitude, hass.config.longitude)
    except DfsZoneError as error:
        _LOGGER.debug("Could not tell the DFS zone from the home location: %s", error)
        return None


def detected_zone_sentence(zone: int | None) -> str:
    """Return the sentence the zone step shows above the dropdown."""
    if zone is None:
        return (
            "Home Assistant's home location does not fall in a zone, so pick the zone your "
            "home is in from NESO's 12_Zones_DFS.geojson."
        )
    return (
        f"Zone {zone} covers Home Assistant's home location, so it is already picked; "
        "change it if that is wrong."
    )


def zone_selector(zones: list[int]) -> SelectSelector:
    """Return a dropdown of the zones that have units."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value=str(zone), label=f"Zone {zone}") for zone in zones
            ],
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


def history_selector() -> NumberSelector:
    """Return a box for how many days of past sessions to keep."""
    return NumberSelector(
        NumberSelectorConfig(
            min=0,
            max=MAXIMUM_HISTORY_DAYS,
            step=1,
            unit_of_measurement="days",
            mode=NumberSelectorMode.BOX,
        )
    )


def provider_selector(units: list[DfsUnit], *, optional: bool) -> SelectSelector:
    """Return a dropdown of the providers with a unit in the chosen zone."""
    options = [SelectOptionDict(value=unit.unit_id, label=unit.label) for unit in units]
    if optional:
        options.insert(0, SelectOptionDict(value=NONE, label="No comparison"))
    return SelectSelector(
        SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
    )


class NesoDfsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Pick a zone, then the provider to watch in it."""

    VERSION = 1

    def __init__(self) -> None:
        """Start with an empty catalogue and no zone chosen."""
        self._catalogue: list[DfsUnit] = []
        self._zone: int | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the DFS zone."""
        if not self._catalogue:
            self._catalogue = await async_fetch_catalogue(self.hass)
        if not self._catalogue:
            return self.async_abort(reason="cannot_connect")

        if user_input is not None:
            self._zone = int(user_input[CONF_ZONE])
            return await self.async_step_provider()

        zones = zones_of(self._catalogue)
        detected = await async_detect_zone(self.hass)
        if detected not in zones:
            detected = None
        default_zone = unit_by_id(self._catalogue, DEFAULT_UNIT_ID)
        default_zone_number = (
            detected
            if detected is not None
            else default_zone.zone
            if default_zone
            else zones[0]
        )
        return self.async_show_form(
            step_id="user",
            description_placeholders={"detected": detected_zone_sentence(detected)},
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ZONE, default=str(default_zone_number)): zone_selector(
                        zones
                    )
                }
            ),
        )

    async def async_step_provider(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the provider to watch, and optionally one to compare with."""
        assert self._zone is not None
        units = units_in_zone(self._catalogue, self._zone)

        if user_input is not None:
            unit = unit_by_id(units, user_input[CONF_UNIT_ID])
            assert unit is not None
            await self.async_set_unique_id(unit.unit_id)
            self._abort_if_unique_id_configured()

            comparison = user_input.get(CONF_COMPARISON_UNIT_ID, NONE)
            return self.async_create_entry(
                title=f"{unit.participant} (zone {unit.zone})",
                data={
                    CONF_UNIT_ID: unit.unit_id,
                    CONF_PARTICIPANT_NAME: unit.participant,
                    CONF_ZONE: unit.zone,
                    CONF_COMPARISON_UNIT_ID: "" if comparison == NONE else comparison,
                },
            )

        default = unit_by_id(units, DEFAULT_UNIT_ID) or units[0]
        return self.async_show_form(
            step_id="provider",
            description_placeholders={"zone": str(self._zone)},
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_UNIT_ID, default=default.unit_id): provider_selector(
                        units, optional=False
                    ),
                    vol.Optional(CONF_COMPARISON_UNIT_ID, default=NONE): provider_selector(
                        units, optional=True
                    ),
                }
            ),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow for an existing entry."""
        return NesoDfsOptionsFlow()


class NesoDfsOptionsFlow(OptionsFlow):
    """Change the comparison provider and how much history is kept."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the comparison provider, from the entry's own zone."""
        entry = self.config_entry
        watched = entry.data[CONF_UNIT_ID]

        if user_input is not None:
            comparison = user_input.get(CONF_COMPARISON_UNIT_ID, NONE)
            return self.async_create_entry(
                data={
                    CONF_COMPARISON_UNIT_ID: "" if comparison == NONE else comparison,
                    CONF_HISTORY_DAYS: int(
                        user_input.get(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS)
                    ),
                }
            )

        catalogue = await async_fetch_catalogue(self.hass)
        if not catalogue:
            return self.async_abort(reason="cannot_connect")

        units = [
            unit
            for unit in units_in_zone(catalogue, entry.data[CONF_ZONE])
            if unit.unit_id != watched
        ]
        current = {**entry.data, **entry.options}.get(CONF_COMPARISON_UNIT_ID) or NONE
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_COMPARISON_UNIT_ID, default=current): provider_selector(
                        units, optional=True
                    ),
                    vol.Optional(
                        CONF_HISTORY_DAYS,
                        default=entry.options.get(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS),
                    ): history_selector(),
                }
            ),
        )
