"""Polling behaviour: what is queried, when, and what it alerts on."""

from __future__ import annotations

from aiohttp import ClientError
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.neso_dfs.const import CONF_HISTORY_DAYS, CONF_PARTICIPANT_NAME

from .conftest import (
    EVENT_DAY,
    REQUIREMENT_URL,
    UTILISATION_URL,
    load_response,
    response_of,
)


async def setup_entry(hass: HomeAssistant, config_entry: MockConfigEntry):
    """Set up the entry and return its coordinator."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry.runtime_data


def utilisation_calls(aioclient_mock) -> int:
    """Return how many times the utilisation report was queried."""
    return sum(1 for call in aioclient_mock.mock_calls if "3ebf77d7" in str(call[1]))


async def test_an_event_day_yields_one_window_and_one_alert(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    neso_api,
    new_window_events: list,
    freezer,
) -> None:
    freezer.move_to(EVENT_DAY)

    coordinator = await setup_entry(hass, config_entry)

    assert coordinator.last_update_success
    assert coordinator.data.polled_utilisation
    assert len(coordinator.data.windows) == 1
    assert coordinator.data.windows[0].comparison_unit_id == "OCTO-10-Z10"
    assert len(new_window_events) == 1


async def test_the_bid_deadline_comes_from_the_requirement(
    hass: HomeAssistant, config_entry: MockConfigEntry, neso_api, freezer
) -> None:
    freezer.move_to("2026-12-08 09:00:00+00:00")

    coordinator = await setup_entry(hass, config_entry)

    deadline = coordinator.data.next_bid_deadline(coordinator.data.last_polled)
    assert deadline is not None
    assert deadline.strftime("%Y-%m-%d %H:%M") == "2026-12-08 12:00"


async def test_a_day_without_a_zone_requirement_skips_the_utilisation_query(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock,
    new_window_events: list,
    freezer,
) -> None:
    freezer.move_to("2026-12-09 10:00:00+00:00")
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_no_zone_10.json"))
    aioclient_mock.get(UTILISATION_URL, json=load_response("utilisation_2026-12-08.json"))

    coordinator = await setup_entry(hass, config_entry)

    assert coordinator.last_update_success
    assert not coordinator.data.polled_utilisation
    assert utilisation_calls(aioclient_mock) == 0
    assert new_window_events == []


async def test_a_requirement_closed_to_the_participant_skips_the_query(
    hass: HomeAssistant, aioclient_mock, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_2026-12-08.json"))
    aioclient_mock.get(UTILISATION_URL, json=load_response("utilisation_2026-12-08.json"))
    entry = MockConfigEntry(
        domain="neso_dfs",
        unique_id="HILD-10-Z10",
        data={"unit_id": "HILD-10-Z10", CONF_PARTICIPANT_NAME: "BRITISH GAS TRADING"},
    )

    coordinator = await setup_entry(hass, entry)

    assert not coordinator.data.polled_utilisation
    assert utilisation_calls(aioclient_mock) == 0


async def test_yesterdays_requirement_does_not_open_todays_poll(
    hass: HomeAssistant, aioclient_mock, freezer
) -> None:
    freezer.move_to("2026-12-10 10:00:00+00:00")
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_2026-12-08.json"))
    aioclient_mock.get(UTILISATION_URL, json=load_response("utilisation_2026-12-08.json"))
    entry = MockConfigEntry(domain="neso_dfs", data={"unit_id": "HILD-10-Z10"})

    coordinator = await setup_entry(hass, entry)

    assert not coordinator.data.polled_utilisation
    assert utilisation_calls(aioclient_mock) == 0


async def test_an_empty_utilisation_report_alerts_on_nothing(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock,
    new_window_events: list,
    freezer,
) -> None:
    freezer.move_to(EVENT_DAY)
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_2026-12-08.json"))
    aioclient_mock.get(UTILISATION_URL, json=response_of([]))

    coordinator = await setup_entry(hass, config_entry)

    assert coordinator.data.windows == ()
    assert new_window_events == []


async def test_a_failed_poll_keeps_the_known_windows_and_alerts_on_nothing(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    neso_api,
    new_window_events: list,
    freezer,
) -> None:
    freezer.move_to(EVENT_DAY)
    coordinator = await setup_entry(hass, config_entry)
    known = coordinator.data.windows

    neso_api.clear_requests()
    neso_api.get(REQUIREMENT_URL, exc=ClientError("connection reset"))
    await coordinator.async_refresh()

    assert not coordinator.last_update_success
    assert coordinator.data.windows == known
    assert len(new_window_events) == 1


async def test_a_second_poll_of_the_same_day_alerts_only_once(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    neso_api,
    new_window_events: list,
    freezer,
) -> None:
    freezer.move_to(EVENT_DAY)
    coordinator = await setup_entry(hass, config_entry)

    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert coordinator.last_update_success
    assert len(new_window_events) == 1


async def test_an_unreadable_dataset_fails_the_poll_loudly(
    hass: HomeAssistant, config_entry: MockConfigEntry, aioclient_mock, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    aioclient_mock.get(REQUIREMENT_URL, json=response_of([{"Delivery Date": "2026-12-08"}]))

    config_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(config_entry.entry_id)


async def test_windows_before_today_are_dropped_when_nothing_is_polled(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    neso_api,
    freezer,
) -> None:
    freezer.move_to(EVENT_DAY)
    coordinator = await setup_entry(hass, config_entry)
    assert coordinator.data.windows

    freezer.move_to("2026-12-20 10:00:00+00:00")
    neso_api.clear_requests()
    neso_api.get(REQUIREMENT_URL, json=load_response("requirement_no_zone_10.json"))
    await coordinator.async_refresh()

    assert coordinator.data.windows == ()


async def test_a_failure_reading_the_utilisation_report_fails_the_poll(
    hass: HomeAssistant, config_entry: MockConfigEntry, aioclient_mock, freezer
) -> None:
    freezer.move_to(EVENT_DAY)
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_2026-12-08.json"))
    aioclient_mock.get(UTILISATION_URL, exc=ClientError("connection reset"))
    config_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(config_entry.entry_id)


async def test_history_backfills_past_sessions_without_alerting(
    hass: HomeAssistant,
    aioclient_mock,
    new_window_events: list,
    freezer,
) -> None:
    freezer.move_to("2026-12-11 10:00:00+00:00")
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_no_zone_10.json"))
    aioclient_mock.get(UTILISATION_URL, json=load_response("utilisation_2026-12-08.json"))
    entry = MockConfigEntry(
        domain="neso_dfs",
        data={"unit_id": "HILD-10-Z10"},
        options={CONF_HISTORY_DAYS: 7},
    )

    coordinator = await setup_entry(hass, entry)

    assert utilisation_calls(aioclient_mock) == 1
    assert "2026-12-04" in str(aioclient_mock.mock_calls[-1][1])
    assert len(coordinator.data.windows) == 1
    assert new_window_events == []


async def test_history_drops_sessions_older_than_the_window(
    hass: HomeAssistant, aioclient_mock, freezer
) -> None:
    freezer.move_to("2026-12-11 10:00:00+00:00")
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_no_zone_10.json"))
    aioclient_mock.get(UTILISATION_URL, json=load_response("utilisation_2026-12-08.json"))
    entry = MockConfigEntry(
        domain="neso_dfs",
        data={"unit_id": "HILD-10-Z10"},
        options={CONF_HISTORY_DAYS: 1},
    )

    coordinator = await setup_entry(hass, entry)

    assert coordinator.data.windows == ()
