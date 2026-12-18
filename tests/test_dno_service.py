"""The lookup_dno action."""

from __future__ import annotations

import pytest
import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.neso_dfs.const import DOMAIN, SERVICE_LOOKUP_DNO

from .conftest import EVENT_DAY
from .test_dno import ENWL_GRID, LONDON_GRID, POSTCODE_URL, REVERSE_URL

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


async def test_the_action_resolves_a_postcode(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, dno_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    dno_api.get(POSTCODE_URL, json={"status": 200, "result": LONDON_GRID})
    await setup_entry(hass, config_entry)

    response = await hass.services.async_call(
        DOMAIN,
        SERVICE_LOOKUP_DNO,
        {"postcode": "E1 6AN"},
        blocking=True,
        return_response=True,
    )

    assert response == LONDON


async def test_the_action_resolves_a_position(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, dno_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    dno_api.get(REVERSE_URL, json={"status": 200, "result": [ENWL_GRID]})
    await setup_entry(hass, config_entry)

    response = await hass.services.async_call(
        DOMAIN,
        SERVICE_LOOKUP_DNO,
        {"latitude": 51.5, "longitude": -0.12},
        blocking=True,
        return_response=True,
    )

    assert response["dno_id"] == 16
    assert response["postcode"] == "M1 1AE"


async def test_a_lookup_that_cannot_resolve_reports_a_readable_error(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, dno_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    dno_api.get(POSTCODE_URL, status=404, json={"status": 404, "error": "Postcode not found"})
    await setup_entry(hass, config_entry)

    with pytest.raises(HomeAssistantError, match="Postcode not found"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_LOOKUP_DNO,
            {"postcode": "E1 6AN"},
            blocking=True,
            return_response=True,
        )


async def test_a_postcode_and_coordinates_together_are_rejected(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    await setup_entry(hass, config_entry)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_LOOKUP_DNO,
            {"postcode": "E1 6AN", "latitude": 51.5, "longitude": -0.12},
            blocking=True,
            return_response=True,
        )


async def test_a_latitude_without_a_longitude_is_rejected(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    await setup_entry(hass, config_entry)

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_LOOKUP_DNO,
            {"latitude": 51.5},
            blocking=True,
            return_response=True,
        )
