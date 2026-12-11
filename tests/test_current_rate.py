"""The rate being earned during a session, which changes every half-hour."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from .conftest import EVENT_DAY

RATE = "sensor.neso_dfs_hild_10_z10_current_session_rate"


async def setup_entry(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Set up the entry and wait for its entities."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


async def move_to(hass: HomeAssistant, freezer, moment: str) -> str:
    """Advance the clock and return the sensor's state."""
    freezer.move_to(f"2026-12-08 {moment}:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    return hass.states.get(RATE).state


async def test_the_rate_is_unknown_before_the_session_starts(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)

    await setup_entry(hass, config_entry)

    assert hass.states.get(RATE).state == "unknown"
    assert hass.states.get(RATE).attributes["unit_of_measurement"] == "p/kWh"


async def test_the_rate_follows_the_half_hour_being_paid_for(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 15:59:00+00:00")
    await setup_entry(hass, config_entry)
    assert hass.states.get(RATE).state == "unknown"

    first = await move_to(hass, freezer, "16:00")
    still_first = await move_to(hass, freezer, "16:15")
    second = await move_to(hass, freezer, "16:30")

    assert first == "25.647", "the 16:00 half-hour was accepted at 256.47 GBP/MWh"
    assert still_first == first, "the rate holds for the whole half-hour"
    assert second != first, "the 16:30 half-hour has its own price"


async def test_the_rate_is_unknown_again_once_the_session_ends(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 22:59:00+00:00")
    await setup_entry(hass, config_entry)
    assert hass.states.get(RATE).state != "unknown"

    assert await move_to(hass, freezer, "23:00") == "unknown"


async def test_the_rate_names_what_is_being_paid_for(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 17:00:00+00:00")

    await setup_entry(hass, config_entry)

    attributes = hass.states.get(RATE).attributes
    assert attributes["action"] == "reduce"
    assert attributes["event_id"] == "248"
    assert attributes["session_end"].isoformat() == "2026-12-08T23:00:00+00:00"


async def test_the_session_sensor_reports_the_same_rate(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 17:00:00+00:00")

    await setup_entry(hass, config_entry)

    in_progress = hass.states.get("binary_sensor.neso_dfs_hild_10_z10_session_in_progress")
    assert in_progress.state == "on"
    assert str(in_progress.attributes["rate_pence_per_kwh"]) == hass.states.get(RATE).state
