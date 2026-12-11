"""One alert per new or extended window, and none for a window seen before."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from custom_components.neso_dfs.alerter import WindowAlerter
from custom_components.neso_dfs.const import STORAGE_VERSION
from custom_components.neso_dfs.parsing import parse_half_hour
from custom_components.neso_dfs.windows import build_windows

from .conftest import utilisation_records

STORAGE_KEY = "neso_dfs.alerted_windows.test"


def saved_windows() -> list:
    """Return the windows built from the saved event day."""
    return build_windows(
        [parse_half_hour(record) for record in utilisation_records()], "HILD-10-Z10"
    )


async def alerter_for(hass: HomeAssistant) -> WindowAlerter:
    """Return an alerter sharing the test's storage key."""
    alerter = WindowAlerter(hass, Store(hass, STORAGE_VERSION, STORAGE_KEY))
    await alerter.async_load()
    return alerter


async def test_a_new_window_is_announced_once(
    hass: HomeAssistant, new_window_events: list
) -> None:
    alerter = await alerter_for(hass)

    announced = await alerter.async_announce(saved_windows())
    await hass.async_block_till_done()

    assert len(announced) == 1
    assert len(new_window_events) == 1
    event = new_window_events[0].data
    assert event["is_update"] is False
    assert event["direction"] == "Downwards"
    assert event["duration_minutes"] == 420
    assert event["minimum_price_pence_per_kwh"] == 16.081
    assert "Check the Uswitch app to join" in event["summary"]


async def test_the_same_window_seen_again_is_not_announced(
    hass: HomeAssistant, new_window_events: list
) -> None:
    alerter = await alerter_for(hass)
    await alerter.async_announce(saved_windows())

    assert await alerter.async_announce(saved_windows()) == []
    await hass.async_block_till_done()
    assert len(new_window_events) == 1


async def test_a_window_extended_by_a_later_poll_is_announced_as_an_update(
    hass: HomeAssistant, new_window_events: list
) -> None:
    alerter = await alerter_for(hass)
    [window] = saved_windows()
    await alerter.async_announce([window])

    extended = replace(window, end=window.end + timedelta(hours=1))
    announced = await alerter.async_announce([extended])
    await hass.async_block_till_done()

    assert announced == [extended]
    assert len(new_window_events) == 2
    assert new_window_events[1].data["is_update"] is True
    assert "extended" in new_window_events[1].data["summary"]


async def test_a_window_that_shrinks_is_not_announced_again(
    hass: HomeAssistant, new_window_events: list
) -> None:
    alerter = await alerter_for(hass)
    [window] = saved_windows()
    await alerter.async_announce([window])

    shortened = replace(window, end=window.end - timedelta(hours=1))

    assert await alerter.async_announce([shortened]) == []
    await hass.async_block_till_done()
    assert len(new_window_events) == 1


async def test_windows_announced_before_a_restart_stay_announced(
    hass: HomeAssistant, new_window_events: list
) -> None:
    await (await alerter_for(hass)).async_announce(saved_windows())
    await hass.async_block_till_done()

    after_restart = await alerter_for(hass)

    assert await after_restart.async_announce(saved_windows()) == []
    assert len(new_window_events) == 1


async def test_nothing_is_announced_for_an_empty_poll(
    hass: HomeAssistant, new_window_events: list
) -> None:
    alerter = await alerter_for(hass)

    assert await alerter.async_announce([]) == []
    await hass.async_block_till_done()
    assert new_window_events == []
