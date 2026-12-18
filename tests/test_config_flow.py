"""Setting up a provider: the zone comes from Home Assistant's home location."""

from __future__ import annotations

from aiohttp import ClientError
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.neso_dfs.const import (
    CONF_COMPARISON_UNIT_ID,
    CONF_PARTICIPANT_NAME,
    CONF_POSTCODE,
    CONF_UNIT_ID,
    CONF_ZONE,
    DOMAIN,
)
from custom_components.neso_dfs.zones import POSTCODE_URL

from .conftest import (
    DFS_ZONES_URL,
    REQUIREMENT_URL,
    UNITS_URL,
    UTILISATION_URL,
    load_response,
)

HILDEBRAND = "HILD-10-Z10"
OCTOPUS = "OCTO-10-Z10"

#: Inside the fixture's zone 10 (longitude 3..5, latitude 51..53).
ZONE_10_LATITUDE = 52.0
ZONE_10_LONGITUDE = 4.0

SW1A_POSTCODE = POSTCODE_URL.format(postcode="SW1A1AA")


def units_offered(result: dict, field: str) -> list[str]:
    """Return the values a dropdown in ``result`` offers."""
    selector = result["data_schema"].schema[field]
    return [option["value"] for option in selector.config["options"]]


def place_home(
    hass: HomeAssistant,
    latitude: float = ZONE_10_LATITUDE,
    longitude: float = ZONE_10_LONGITUDE,
) -> None:
    """Put Home Assistant's home location inside zone 10."""
    hass.config.latitude = latitude
    hass.config.longitude = longitude


async def start_flow(hass: HomeAssistant) -> dict:
    """Open the config flow."""
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


async def test_the_zone_comes_from_the_home_location_with_no_question(
    hass: HomeAssistant, aioclient_mock, zones_api
) -> None:
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    place_home(hass)

    result = await start_flow(hass)

    assert result["step_id"] == "provider"
    assert result["description_placeholders"] == {"zone": "10"}


async def test_the_provider_step_offers_only_that_zones_providers(
    hass: HomeAssistant, aioclient_mock, zones_api
) -> None:
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    place_home(hass)

    result = await start_flow(hass)

    offered = units_offered(result, CONF_UNIT_ID)
    assert HILDEBRAND in offered
    assert all(unit_id.endswith("-Z10") for unit_id in offered)


async def test_the_flow_asks_for_a_postcode_when_the_home_location_is_in_no_zone(
    hass: HomeAssistant, aioclient_mock, zones_api
) -> None:
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    # The test harness puts HA in San Diego, well outside the fixture zones.

    result = await start_flow(hass)

    assert result["step_id"] == "user"
    fields = [getattr(schema, "schema", None) for schema in result["data_schema"].schema]
    assert CONF_POSTCODE in fields


async def test_entering_a_postcode_reaches_the_provider_step(
    hass: HomeAssistant, aioclient_mock, zones_api
) -> None:
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    aioclient_mock.get(
        SW1A_POSTCODE,
        json={"status": 200, "result": {"latitude": 52.0, "longitude": 4.0}},
    )
    flow = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_POSTCODE: "SW1A 1AA"}
    )

    assert result["step_id"] == "provider"
    assert result["description_placeholders"] == {"zone": "10"}


async def test_an_unknown_postcode_is_reported(
    hass: HomeAssistant, aioclient_mock, zones_api
) -> None:
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    aioclient_mock.get(
        SW1A_POSTCODE, status=404, json={"status": 404, "error": "Postcode not found"}
    )
    flow = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_POSTCODE: "SW1A 1AA"}
    )

    assert result["step_id"] == "user"
    assert result["errors"] == {CONF_POSTCODE: "postcode_not_found"}


async def test_a_postcode_outside_every_zone_is_reported(
    hass: HomeAssistant, aioclient_mock, zones_api
) -> None:
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    aioclient_mock.get(
        SW1A_POSTCODE,
        json={"status": 200, "result": {"latitude": 52.0, "longitude": -5.0}},
    )
    flow = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_POSTCODE: "SW1A 1AA"}
    )

    assert result["step_id"] == "user"
    assert result["errors"] == {CONF_POSTCODE: "not_in_zone"}


async def test_the_flow_stops_when_the_zones_file_cannot_be_read(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    aioclient_mock.get(DFS_ZONES_URL, status=503, text="unavailable")
    place_home(hass)

    result = await start_flow(hass)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"


async def test_the_comparison_dropdown_can_be_left_at_no_comparison(
    hass: HomeAssistant, aioclient_mock, zones_api
) -> None:
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    place_home(hass)
    flow = await start_flow(hass)

    assert units_offered(flow, CONF_COMPARISON_UNIT_ID)[0] == "none"

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_UNIT_ID: HILDEBRAND, CONF_COMPARISON_UNIT_ID: "none"}
    )

    assert result["data"][CONF_COMPARISON_UNIT_ID] == ""


async def test_picking_a_provider_creates_the_entry(
    hass: HomeAssistant, aioclient_mock, zones_api
) -> None:
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    place_home(hass)
    flow = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_UNIT_ID: HILDEBRAND, CONF_COMPARISON_UNIT_ID: OCTOPUS}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "HILDEBRAND TECHNOLOGY LIMITED (zone 10)"
    assert result["data"] == {
        CONF_UNIT_ID: HILDEBRAND,
        CONF_PARTICIPANT_NAME: "HILDEBRAND TECHNOLOGY LIMITED",
        CONF_ZONE: 10,
        CONF_COMPARISON_UNIT_ID: OCTOPUS,
    }


async def test_the_participant_name_comes_from_neso_not_from_typing(
    hass: HomeAssistant, aioclient_mock, zones_api
) -> None:
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    place_home(hass)
    flow = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_UNIT_ID: "INFI-14-Z10", CONF_COMPARISON_UNIT_ID: "none"}
    )

    assert result["data"][CONF_PARTICIPANT_NAME] == "INFINIS LIMITED"
    assert result["data"][CONF_ZONE] == 10


async def test_the_same_provider_and_zone_cannot_be_added_twice(
    hass: HomeAssistant, config_entry: MockConfigEntry, aioclient_mock, zones_api
) -> None:
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    config_entry.add_to_hass(hass)
    place_home(hass)
    flow = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_UNIT_ID: HILDEBRAND, CONF_COMPARISON_UNIT_ID: "none"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_setup_stops_when_the_provider_list_cannot_be_read(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(UNITS_URL, exc=ClientError("connection reset"))

    result = await start_flow(hass)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"


async def test_the_options_flow_offers_the_other_providers_in_the_zone(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 10:00:00+00:00")
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    flow = await hass.config_entries.options.async_init(config_entry.entry_id)

    offered = units_offered(flow, CONF_COMPARISON_UNIT_ID)
    assert HILDEBRAND not in offered, "the watched provider is not its own comparison"
    assert OCTOPUS in offered
    assert all(unit_id.endswith("-Z10") for unit_id in offered if unit_id != "none")


async def test_the_options_flow_changes_the_comparison_provider(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 10:00:00+00:00")
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    flow = await hass.config_entries.options.async_init(config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {CONF_COMPARISON_UNIT_ID: "none"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.runtime_data.comparison_unit_id is None


async def test_the_options_flow_stops_when_the_provider_list_cannot_be_read(
    hass: HomeAssistant, config_entry: MockConfigEntry, aioclient_mock, freezer
) -> None:
    freezer.move_to("2026-12-08 10:00:00+00:00")
    aioclient_mock.get(UNITS_URL, exc=ClientError("connection reset"))
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_2026-12-08.json"))
    aioclient_mock.get(UTILISATION_URL, json=load_response("utilisation_2026-12-08.json"))
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    flow = await hass.config_entries.options.async_init(config_entry.entry_id)

    assert flow["type"] is FlowResultType.ABORT
    assert flow["reason"] == "cannot_connect"
