"""Entity states and the poll schedule."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.neso_dfs.const import STORAGE_KEY_TEMPLATE

from .conftest import EVENT_DAY, REQUIREMENT_URL, load_response

SENSOR = "sensor.neso_dfs_hild_10_z10_next_session"
RATE_SENSOR = "sensor.neso_dfs_hild_10_z10_current_session_rate"
BINARY_SENSOR = "binary_sensor.neso_dfs_hild_10_z10_session_in_progress"
CALENDAR = "calendar.neso_dfs_hild_10_z10_sessions"


def requirement_calls(aioclient_mock) -> int:
    """Return how many times the service requirement resource was read."""
    return sum(1 for call in aioclient_mock.mock_calls if "3635fd80" in str(call[1]))


async def setup_entry(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Set up the entry and wait for its entities."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


async def test_the_next_session_sensor_reports_the_session_and_its_prices(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)

    await setup_entry(hass, config_entry)

    state = hass.states.get(SENSOR)
    assert state is not None
    assert state.state == "2026-12-08T16:00:00+00:00"
    assert state.attributes["direction"] == "Downwards"
    assert state.attributes["action"] == "reduce"
    assert state.attributes["minimum_price_pence_per_kwh"] == 16.081
    assert state.attributes["maximum_price_pence_per_kwh"] == 26.07
    assert state.attributes["duration_minutes"] == 420
    assert state.attributes["comparison_unit_id"] == "OCTO-10-Z10"
    assert state.attributes["zone"] == 10


async def test_the_session_sensor_turns_on_when_the_session_starts(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 15:59:00+00:00")
    await setup_entry(hass, config_entry)
    assert hass.states.get(BINARY_SENSOR).state == STATE_OFF

    freezer.move_to("2026-12-08 16:00:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert hass.states.get(BINARY_SENSOR).state == STATE_ON
    assert hass.states.get(BINARY_SENSOR).attributes["action"] == "reduce"


async def test_the_session_sensor_turns_off_when_the_session_ends(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 22:59:00+00:00")
    await setup_entry(hass, config_entry)
    assert hass.states.get(BINARY_SENSOR).state == STATE_ON

    freezer.move_to("2026-12-08 23:00:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert hass.states.get(BINARY_SENSOR).state == STATE_OFF
    assert hass.states.get(BINARY_SENSOR).attributes == {
        "friendly_name": "NESO DFS HILD-10-Z10 Session in progress"
    }


async def test_refreshes_happen_only_at_the_scheduled_times(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 09:00:00+00:00")
    await setup_entry(hass, config_entry)
    polls = requirement_calls(neso_api)

    async def advance_to(moment: str) -> int:
        freezer.move_to(f"2026-12-08 {moment}:00+00:00")
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
        return requirement_calls(neso_api)

    assert await advance_to("09:30") == polls
    assert await advance_to("10:00") == polls + 1
    assert await advance_to("10:30") == polls + 2
    assert await advance_to("14:00") == polls + 3
    assert await advance_to("14:30") == polls + 3
    assert await advance_to("16:00") == polls + 3


async def test_the_schedule_follows_uk_time_not_the_home_assistant_time_zone(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    await hass.config.async_update(time_zone="America/New_York")
    freezer.move_to("2026-12-08 09:00:00+00:00")
    await setup_entry(hass, config_entry)
    polls = requirement_calls(neso_api)

    freezer.move_to("2026-12-08 15:00:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert requirement_calls(neso_api) == polls, "10:00 in New York is not a poll time"

    freezer.move_to("2026-12-09 10:00:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert requirement_calls(neso_api) == polls + 1


async def test_an_entry_can_be_unloaded(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    await setup_entry(hass, config_entry)

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.NOT_LOADED
    assert hass.states.get(SENSOR).state == "unavailable"


async def test_changing_the_comparison_unit_reloads_the_entry(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    await setup_entry(hass, config_entry)

    hass.config_entries.async_update_entry(config_entry, options={"comparison_unit_id": ""})
    await hass.async_block_till_done()

    assert config_entry.runtime_data.comparison_unit_id is None
    assert hass.states.get(SENSOR).attributes.get("comparison_unit_id") is None


async def test_a_poll_outside_an_event_day_leaves_the_sensors_empty(
    hass: HomeAssistant, config_entry: MockConfigEntry, aioclient_mock, freezer
) -> None:
    freezer.move_to("2026-12-09 10:00:00+00:00")
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_no_zone_10.json"))

    await setup_entry(hass, config_entry)

    state = hass.states.get(SENSOR)
    assert state.state == "unknown"
    assert state.attributes["requirement_open"] is False
    assert state.attributes["session_count"] == 0


async def test_time_moves_on_without_a_known_session(
    hass: HomeAssistant, config_entry: MockConfigEntry, aioclient_mock, freezer
) -> None:
    freezer.move_to("2026-12-09 10:00:00+00:00")
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_no_zone_10.json"))
    await setup_entry(hass, config_entry)

    freezer.move_to(dt_util.utcnow() + timedelta(hours=2))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert hass.states.get(BINARY_SENSOR).state == STATE_OFF


async def test_removing_an_entry_deletes_its_stored_alert_state(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer, hass_storage
) -> None:
    freezer.move_to(EVENT_DAY)
    await setup_entry(hass, config_entry)
    key = STORAGE_KEY_TEMPLATE.format(entry_id=config_entry.entry_id)
    assert key in hass_storage

    await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()

    assert key not in hass_storage


async def test_setup_and_removal_are_logged(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer, caplog
) -> None:
    freezer.move_to(EVENT_DAY)

    with caplog.at_level(logging.INFO, logger="custom_components.neso_dfs"):
        await setup_entry(hass, config_entry)
        await hass.config_entries.async_remove(config_entry.entry_id)
        await hass.async_block_till_done()

    messages = [record.getMessage() for record in caplog.records]
    assert any("NESO DFS ready for HILDEBRAND" in message for message in messages)
    assert any("Removed NESO DFS for unit HILD-10-Z10" in message for message in messages)
    assert any("New DFS window" in message for message in messages)


async def test_unloading_an_entry_is_logged(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer, caplog
) -> None:
    freezer.move_to(EVENT_DAY)
    await setup_entry(hass, config_entry)

    with caplog.at_level(logging.INFO, logger="custom_components.neso_dfs"):
        assert await hass.config_entries.async_unload(config_entry.entry_id)
        await hass.async_block_till_done()

    messages = [record.getMessage() for record in caplog.records]
    assert any("Unloaded NESO DFS for unit HILD-10-Z10" in message for message in messages)
