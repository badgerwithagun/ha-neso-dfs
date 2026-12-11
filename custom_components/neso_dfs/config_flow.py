"""Config and options flows for the NESO DFS integration."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import NesoApiError, NesoDataPortalClient
from .const import (
    CONF_COMPARISON_UNIT_ID,
    CONF_PARTICIPANT_NAME,
    CONF_UNIT_ID,
    DEFAULT_COMPARISON_UNIT_ID,
    DEFAULT_PARTICIPANT_NAME,
    DEFAULT_UNIT_ID,
    DOMAIN,
)
from .parsing import GRID_ZONE, is_unit_id

_LOGGER = logging.getLogger(__name__)


class NesoDfsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the DFS unit to watch."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect and validate the unit configuration."""
        errors: dict[str, str] = {}

        if user_input is not None:
            unit_id = user_input[CONF_UNIT_ID].strip().upper()
            comparison_unit_id = (
                (user_input.get(CONF_COMPARISON_UNIT_ID) or "").strip().upper()
            )

            if not is_unit_id(unit_id):
                errors[CONF_UNIT_ID] = "invalid_unit_id"
            if comparison_unit_id and not is_unit_id(comparison_unit_id):
                errors[CONF_COMPARISON_UNIT_ID] = "invalid_unit_id"

            if not errors:
                await self.async_set_unique_id(unit_id)
                self._abort_if_unique_id_configured()

                if not await self._async_endpoint_reachable():
                    errors["base"] = "cannot_connect"

            if not errors:
                return self.async_create_entry(
                    title=f"NESO DFS {unit_id}",
                    data={
                        CONF_UNIT_ID: unit_id,
                        CONF_PARTICIPANT_NAME: user_input[CONF_PARTICIPANT_NAME].strip(),
                        CONF_COMPARISON_UNIT_ID: comparison_unit_id,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_UNIT_ID, default=DEFAULT_UNIT_ID): str,
                        vol.Required(
                            CONF_PARTICIPANT_NAME, default=DEFAULT_PARTICIPANT_NAME
                        ): str,
                        vol.Optional(
                            CONF_COMPARISON_UNIT_ID,
                            default=DEFAULT_COMPARISON_UNIT_ID,
                        ): str,
                    }
                ),
                user_input,
            ),
            errors=errors,
        )

    async def _async_endpoint_reachable(self) -> bool:
        """Return whether the NESO data portal answers a requirement query."""
        client = NesoDataPortalClient(async_get_clientsession(self.hass))
        try:
            await client.async_fetch_service_requirements(datetime.now(GRID_ZONE).date())
        except NesoApiError as error:
            _LOGGER.debug("NESO data portal unreachable during setup: %s", error)
            return False
        return True

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> OptionsFlow:
        """Return the options flow for an existing entry."""
        return NesoDfsOptionsFlow()


class NesoDfsOptionsFlow(OptionsFlow):
    """Change the participant name and comparison unit after setup."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect and validate the changed options."""
        errors: dict[str, str] = {}
        entry = self.config_entry

        if user_input is not None:
            comparison_unit_id = (
                (user_input.get(CONF_COMPARISON_UNIT_ID) or "").strip().upper()
            )
            if comparison_unit_id and not is_unit_id(comparison_unit_id):
                errors[CONF_COMPARISON_UNIT_ID] = "invalid_unit_id"

            if not errors:
                return self.async_create_entry(
                    data={
                        CONF_PARTICIPANT_NAME: user_input[CONF_PARTICIPANT_NAME].strip(),
                        CONF_COMPARISON_UNIT_ID: comparison_unit_id,
                    }
                )

        current = {**entry.data, **entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(
                            CONF_PARTICIPANT_NAME,
                            default=current.get(
                                CONF_PARTICIPANT_NAME, DEFAULT_PARTICIPANT_NAME
                            ),
                        ): str,
                        vol.Optional(
                            CONF_COMPARISON_UNIT_ID,
                            default=current.get(CONF_COMPARISON_UNIT_ID, ""),
                        ): str,
                    }
                ),
                user_input,
            ),
            errors=errors,
        )
