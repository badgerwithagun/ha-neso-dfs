"""Setting up and reconfiguring a DFS unit from the user interface."""

from __future__ import annotations

from aiohttp import ClientError
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.neso_dfs.const import (
    CONF_COMPARISON_UNIT_ID,
    CONF_PARTICIPANT_NAME,
    CONF_UNIT_ID,
    DEFAULT_PARTICIPANT_NAME,
    DEFAULT_UNIT_ID,
    DOMAIN,
)

from .conftest import REQUIREMENT_URL, load_response

VALID_INPUT = {
    CONF_UNIT_ID: "hild-10-z10",
    CONF_PARTICIPANT_NAME: DEFAULT_PARTICIPANT_NAME,
    CONF_COMPARISON_UNIT_ID: "octo-10-z10",
}


async def start_flow(hass: HomeAssistant) -> dict:
    """Open the user step of the config flow."""
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


async def test_a_unit_can_be_set_up_from_the_user_interface(
    hass: HomeAssistant, aioclient_mock, freezer
) -> None:
    freezer.move_to("2026-12-08 10:00:00+00:00")
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_2026-12-08.json"))
    flow = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(flow["flow_id"], VALID_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"NESO DFS {DEFAULT_UNIT_ID}"
    assert result["data"] == {
        CONF_UNIT_ID: DEFAULT_UNIT_ID,
        CONF_PARTICIPANT_NAME: DEFAULT_PARTICIPANT_NAME,
        CONF_COMPARISON_UNIT_ID: "OCTO-10-Z10",
    }


async def test_a_malformed_unit_id_is_refused_without_calling_neso(
    hass: HomeAssistant, aioclient_mock
) -> None:
    flow = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {**VALID_INPUT, CONF_UNIT_ID: "hildebrand"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_UNIT_ID: "invalid_unit_id"}
    assert aioclient_mock.call_count == 0


async def test_a_malformed_comparison_unit_id_is_refused(hass: HomeAssistant) -> None:
    flow = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {**VALID_INPUT, CONF_COMPARISON_UNIT_ID: "octopus"}
    )

    assert result["errors"] == {CONF_COMPARISON_UNIT_ID: "invalid_unit_id"}


async def test_an_unreachable_portal_is_reported_and_can_be_retried(
    hass: HomeAssistant, aioclient_mock, freezer
) -> None:
    freezer.move_to("2026-12-08 10:00:00+00:00")
    aioclient_mock.get(REQUIREMENT_URL, exc=ClientError("connection reset"))
    flow = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(flow["flow_id"], VALID_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    aioclient_mock.clear_requests()
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_2026-12-08.json"))
    retried = await hass.config_entries.flow.async_configure(flow["flow_id"], VALID_INPUT)

    assert retried["type"] is FlowResultType.CREATE_ENTRY


async def test_the_same_unit_cannot_be_added_twice(
    hass: HomeAssistant, config_entry: MockConfigEntry, aioclient_mock
) -> None:
    config_entry.add_to_hass(hass)
    flow = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(flow["flow_id"], VALID_INPUT)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_a_comparison_unit_is_optional(
    hass: HomeAssistant, aioclient_mock, freezer
) -> None:
    freezer.move_to("2026-12-08 10:00:00+00:00")
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_2026-12-08.json"))
    flow = await start_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {**VALID_INPUT, CONF_COMPARISON_UNIT_ID: ""}
    )

    assert result["data"][CONF_COMPARISON_UNIT_ID] == ""


async def test_the_options_flow_changes_the_participant_and_comparison_unit(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 10:00:00+00:00")
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    flow = await hass.config_entries.options.async_init(config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {CONF_PARTICIPANT_NAME: "OCTOPUS ENERGY LIMITED", CONF_COMPARISON_UNIT_ID: ""},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.runtime_data.participant_name == "OCTOPUS ENERGY LIMITED"
    assert config_entry.runtime_data.comparison_unit_id is None


async def test_the_options_flow_refuses_a_malformed_comparison_unit(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 10:00:00+00:00")
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    flow = await hass.config_entries.options.async_init(config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {CONF_PARTICIPANT_NAME: DEFAULT_PARTICIPANT_NAME, CONF_COMPARISON_UNIT_ID: "nope"},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_COMPARISON_UNIT_ID: "invalid_unit_id"}
