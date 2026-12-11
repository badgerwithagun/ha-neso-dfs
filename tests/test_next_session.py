"""The next-session sensor, which must move on without waiting for a poll."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from .conftest import (
    REQUIREMENT_URL,
    UNITS_URL,
    UTILISATION_URL,
    load_response,
    requirement_records,
    response_of,
    utilisation_records,
)

SENSOR = "sensor.neso_dfs_hild_10_z10_next_session"


def two_sessions() -> dict:
    """Return the saved day with its 18:00 and 18:30 half-hours removed.

    That leaves two sessions, 16:00-18:00 and 19:00-23:00.
    """
    return response_of(
        [
            record
            for record in utilisation_records()
            if record["From_Local"] not in {"18:00", "18:30"}
        ]
    )


async def setup_with(hass: HomeAssistant, entry: MockConfigEntry, mock, payload) -> None:
    """Set up the entry against a given utilisation response."""
    mock.get(UNITS_URL, json=load_response("units.json"))
    mock.get(REQUIREMENT_URL, json=load_response("requirement_2026-12-08.json"))
    mock.get(UTILISATION_URL, json=payload)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def move_to(hass: HomeAssistant, freezer, moment: str) -> str:
    """Advance the clock and return the sensor's state."""
    freezer.move_to(f"2026-12-08 {moment}:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    return hass.states.get(SENSOR).state


async def test_the_sensor_moves_to_the_next_session_when_one_ends(
    hass: HomeAssistant, config_entry: MockConfigEntry, aioclient_mock, freezer
) -> None:
    freezer.move_to("2026-12-08 17:59:00+00:00")
    await setup_with(hass, config_entry, aioclient_mock, two_sessions())
    assert hass.states.get(SENSOR).state == "2026-12-08T16:00:00+00:00"

    assert await move_to(hass, freezer, "18:00") == "2026-12-08T19:00:00+00:00"


async def test_the_sensor_empties_when_the_last_session_ends(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 22:59:00+00:00")
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(SENSOR).state == "2026-12-08T16:00:00+00:00"

    assert await move_to(hass, freezer, "23:00") == "unknown"


async def test_the_attributes_follow_the_session_the_state_names(
    hass: HomeAssistant, config_entry: MockConfigEntry, aioclient_mock, freezer
) -> None:
    freezer.move_to("2026-12-08 17:59:00+00:00")
    await setup_with(hass, config_entry, aioclient_mock, two_sessions())
    assert hass.states.get(SENSOR).attributes["end"].isoformat() == (
        "2026-12-08T18:00:00+00:00"
    )

    await move_to(hass, freezer, "18:00")

    attributes = hass.states.get(SENSOR).attributes
    assert attributes["end"].isoformat() == "2026-12-08T23:00:00+00:00"
    assert attributes["session_count"] == 2


async def test_a_passed_bid_deadline_stops_being_reported(
    hass: HomeAssistant, config_entry: MockConfigEntry, aioclient_mock, freezer
) -> None:
    """The deadline here is 12:15, which is deliberately not a poll time.

    Only the entity's own timer can clear it; a refresh cannot.
    """
    deadline_at_quarter_past = response_of(
        [
            record | {"DFS Submission Time_Local": "08-12-2026 12:15"}
            for record in requirement_records()
        ]
    )
    freezer.move_to("2026-12-08 12:14:00+00:00")
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    aioclient_mock.get(REQUIREMENT_URL, json=deadline_at_quarter_past)
    aioclient_mock.get(UTILISATION_URL, json=load_response("utilisation_2026-12-08.json"))
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(SENSOR).attributes["next_bid_deadline"] is not None

    freezer.move_to("2026-12-08 12:15:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert hass.states.get(SENSOR).attributes["next_bid_deadline"] is None
