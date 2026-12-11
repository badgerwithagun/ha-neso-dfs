"""Upcoming sessions as calendar events."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import EVENT_DAY

CALENDAR = "calendar.neso_dfs_hild_10_z10_sessions"
LONDON = ZoneInfo("Europe/London")


async def setup_entry(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """Set up the entry and wait for its entities."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


async def events_between(hass: HomeAssistant, start: datetime, end: datetime) -> list[dict]:
    """Return the calendar's events in a range, through the service."""
    response = await hass.services.async_call(
        "calendar",
        "get_events",
        {
            "entity_id": CALENDAR,
            "start_date_time": start.isoformat(),
            "end_date_time": end.isoformat(),
        },
        blocking=True,
        return_response=True,
    )
    return response[CALENDAR]["events"]


async def test_the_next_session_shows_as_the_calendars_current_event(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    await hass.config.async_update(time_zone="Europe/London")
    freezer.move_to(EVENT_DAY)

    await setup_entry(hass, config_entry)

    state = hass.states.get(CALENDAR)
    assert state is not None
    assert state.state == "off", "the 16:00 session has not started at 10:00"
    assert state.attributes["start_time"] == "2026-12-08 16:00:00"
    assert state.attributes["message"] == "DFS reduce — 16.1–26.1p/kWh"


async def test_the_calendar_is_on_while_a_session_runs(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 17:00:00+00:00")

    await setup_entry(hass, config_entry)

    assert hass.states.get(CALENDAR).state == "on"


async def test_an_event_carries_the_expected_rate_of_return(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    await setup_entry(hass, config_entry)

    events = await events_between(
        hass,
        datetime(2026, 12, 8, 0, 0, tzinfo=LONDON),
        datetime(2026, 12, 9, 0, 0, tzinfo=LONDON),
    )

    assert len(events) == 1
    description = events[0]["description"]
    assert "Expected return 16.1–26.1p/kWh for every kWh you reduce." in description
    assert "Unit HILD-10-Z10, NESO event 248." in description
    assert "OCTO-10-Z10 was accepted at 40.0p/kWh." in description


async def test_a_range_before_the_session_returns_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    await setup_entry(hass, config_entry)

    events = await events_between(
        hass,
        datetime(2026, 12, 8, 0, 0, tzinfo=LONDON),
        datetime(2026, 12, 8, 12, 0, tzinfo=LONDON),
    )

    assert events == []


async def test_a_day_with_no_session_has_no_events(
    hass: HomeAssistant, config_entry: MockConfigEntry, aioclient_mock, freezer
) -> None:
    from .conftest import REQUIREMENT_URL, UNITS_URL, load_response

    freezer.move_to("2026-12-09 10:00:00+00:00")
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_no_zone_10.json"))
    await setup_entry(hass, config_entry)

    assert hass.states.get(CALENDAR).state == "off"
    assert (
        await events_between(
            hass,
            datetime(2026, 12, 9, 0, 0, tzinfo=LONDON),
            datetime(2026, 12, 10, 0, 0, tzinfo=LONDON),
        )
        == []
    )
