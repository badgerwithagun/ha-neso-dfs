"""Config and options flows for the NESO DFS integration.

The config flow works the DFS zone out from Home Assistant's home location, so
setup asks only for the provider. When the home location falls in no zone it
asks for the postcode of the home instead. Both flows read the list of units
NESO has published so the provider can be picked from what actually exists.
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
    CONF_POSTCODE,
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
from .zones import (
    DfsZoneError,
    DfsZones,
    async_fetch_position,
    async_fetch_zones,
)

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
    """Find the zone from the home location, then pick the provider to watch in it."""

    VERSION = 1

    def __init__(self) -> None:
        """Start with an empty catalogue, no zone polygons and no zone chosen."""
        self._catalogue: list[DfsUnit] = []
        self._zones: DfsZones | None = None
        self._zone: int | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Work out the zone from the home location, asking for a postcode if it cannot."""
        if not self._catalogue:
            self._catalogue = await async_fetch_catalogue(self.hass)
        if not self._catalogue:
            return self.async_abort(reason="cannot_connect")

        session = async_get_clientsession(self.hass)
        if self._zones is None:
            try:
                self._zones = await async_fetch_zones(session)
            except DfsZoneError as error:
                _LOGGER.debug("Could not read the DFS zones file: %s", error)
                return self.async_abort(reason="cannot_connect")
        zones = zones_of(self._catalogue)

        if user_input is not None:
            return await self._async_step_postcode(session, user_input[CONF_POSTCODE], zones)

        try:
            zone = self._zones.zone_at(
                latitude=self.hass.config.latitude,
                longitude=self.hass.config.longitude,
            )
        except DfsZoneError as error:
            _LOGGER.debug("Home location is in no DFS zone: %s", error)
        else:
            if zone in zones:
                _LOGGER.debug(
                    "Home location (%s, %s) is in DFS zone %s",
                    self.hass.config.latitude,
                    self.hass.config.longitude,
                    zone,
                )
                self._zone = zone
                return await self.async_step_provider()

        return self._show_postcode_form()

    async def _async_step_postcode(
        self, session: Any, postcode: str, zones: list[int]
    ) -> ConfigFlowResult:
        """Place the postcode the user entered in a zone."""
        assert self._zones is not None
        try:
            latitude, longitude = await async_fetch_position(session, postcode)
        except DfsZoneError:
            _LOGGER.debug("Postcode %s could not be resolved", postcode)
            error = "postcode_not_found"
        else:
            try:
                zone = self._zones.zone_at(latitude=latitude, longitude=longitude)
            except DfsZoneError:
                _LOGGER.debug(
                    "Postcode %s (%s, %s) is in no DFS zone", postcode, latitude, longitude
                )
                error = "not_in_zone"
            else:
                if zone in zones:
                    _LOGGER.debug("Postcode %s resolves to DFS zone %s", postcode, zone)
                    self._zone = zone
                    return await self.async_step_provider()
                error = "not_in_zone"
        return self._show_postcode_form({CONF_POSTCODE: error}, postcode)

    def _show_postcode_form(
        self, errors: dict[str, str] | None = None, postcode: str = ""
    ) -> ConfigFlowResult:
        """Ask for the postcode of the home when the home location gives no zone."""
        return self.async_show_form(
            step_id="user",
            errors=errors or {},
            data_schema=vol.Schema({vol.Required(CONF_POSTCODE, default=postcode): str}),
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
            _LOGGER.info(
                "Adding NESO DFS for %s (zone %s, unit %s)",
                unit.participant,
                unit.zone,
                unit.unit_id,
            )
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
            history_days = int(user_input.get(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS))
            _LOGGER.info(
                "Options changed for %s: comparison %s, history %d day(s)",
                watched,
                comparison if comparison != NONE else "none",
                history_days,
            )
            return self.async_create_entry(
                data={
                    CONF_COMPARISON_UNIT_ID: "" if comparison == NONE else comparison,
                    CONF_HISTORY_DAYS: history_days,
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
