"""The lookup_dno action."""

from __future__ import annotations

import pytest
import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.neso_dfs.const import DOMAIN, SERVICE_LOOKUP_DNO

from .conftest import EVENT_DAY
from .test_dno import ENWL_GRID, LONDON_GRID, REVERSE_URL

LONDON = {
    "dno_id": 12,
    "gsp_group": "_C",
    "operator": "UKPN",
    "operator_name": "UK Power Networks",
    "area": "London",
    "postcode": "E1 6AN",
}


async def setup_entry(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Set up the entry so its actions are registered."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


async def test_the_action_resolves_the_home_location(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, dno_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    hass.config.latitude = 51.5
    hass.config.longitude = -0.12
    dno_api.get(REVERSE_URL, json={"status": 200, "result": [LONDON_GRID]})
    await setup_entry(hass, config_entry)

    response = await hass.services.async_call(
        DOMAIN, SERVICE_LOOKUP_DNO, {}, blocking=True, return_response=True
    )

    assert response == LONDON


async def test_the_action_follows_the_home_location_when_it_changes(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, dno_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    hass.config.latitude = 51.5
    hass.config.longitude = -0.12
    dno_api.get(REVERSE_URL, json={"status": 200, "result": [LONDON_GRID]})
    await setup_entry(hass, config_entry)
    await hass.services.async_call(
        DOMAIN, SERVICE_LOOKUP_DNO, {}, blocking=True, return_response=True
    )

    hass.config.latitude = 53.48
    hass.config.longitude = -2.23
    dno_api.get(
        "https://api.postcodes.io/postcodes?lon=-2.23&lat=53.48&limit=1",
        json={"status": 200, "result": [ENWL_GRID]},
    )
    response = await hass.services.async_call(
        DOMAIN, SERVICE_LOOKUP_DNO, {}, blocking=True, return_response=True
    )

    assert response["dno_id"] == 16


async def test_a_lookup_that_cannot_resolve_reports_a_readable_error(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, dno_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    hass.config.latitude = 51.5
    hass.config.longitude = -0.12
    dno_api.get(REVERSE_URL, json={"status": 200, "result": None})
    await setup_entry(hass, config_entry)

    with pytest.raises(HomeAssistantError, match="No postcode lies near"):
        await hass.services.async_call(
            DOMAIN, SERVICE_LOOKUP_DNO, {}, blocking=True, return_response=True
        )


async def test_the_action_takes_no_arguments(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    await setup_entry(hass, config_entry)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_LOOKUP_DNO,
            {"postcode": "E1 6AN"},
            blocking=True,
            return_response=True,
        )
