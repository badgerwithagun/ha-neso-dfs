"""One alert per new or extended window, and none for a window seen before."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from homeassistant.core import HomeAssistant

from custom_components.neso_dfs.alerter import AlertStore, WindowAlerter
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
    alerter = WindowAlerter(hass, AlertStore(hass, STORAGE_VERSION, STORAGE_KEY))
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


async def test_a_session_that_gains_an_earlier_half_hour_is_an_update(
    hass: HomeAssistant, new_window_events: list
) -> None:
    alerter = await alerter_for(hass)
    [window] = saved_windows()
    await alerter.async_announce([window])

    started_earlier = replace(window, start=window.start - timedelta(minutes=30))
    announced = await alerter.async_announce([started_earlier])
    await hass.async_block_till_done()

    assert announced == [started_earlier]
    assert len(new_window_events) == 2
    assert new_window_events[1].data["is_update"] is True


async def test_filling_the_gap_between_two_sessions_alerts_once(
    hass: HomeAssistant, new_window_events: list
) -> None:
    alerter = await alerter_for(hass)
    [whole] = saved_windows()
    first = replace(whole, end=whole.start + timedelta(hours=2))
    second = replace(whole, start=whole.start + timedelta(hours=3))
    await alerter.async_announce([first, second])
    assert len(new_window_events) == 2

    announced = await alerter.async_announce([whole])
    await hass.async_block_till_done()

    assert announced == [whole]
    assert len(new_window_events) == 3
    assert new_window_events[2].data["is_update"] is True


async def test_a_separate_session_on_the_same_day_is_not_an_update(
    hass: HomeAssistant, new_window_events: list
) -> None:
    alerter = await alerter_for(hass)
    [window] = saved_windows()
    await alerter.async_announce([window])

    later = replace(
        window, start=window.end + timedelta(hours=1), end=window.end + timedelta(hours=2)
    )
    await alerter.async_announce([later])
    await hass.async_block_till_done()

    assert len(new_window_events) == 2
    assert new_window_events[1].data["is_update"] is False


async def test_a_different_event_at_the_same_time_is_its_own_session(
    hass: HomeAssistant, new_window_events: list
) -> None:
    alerter = await alerter_for(hass)
    [window] = saved_windows()
    await alerter.async_announce([window])

    other_event = replace(window, event_id="999")
    await alerter.async_announce([other_event])
    await hass.async_block_till_done()

    assert len(new_window_events) == 2
    assert new_window_events[1].data["is_update"] is False


async def test_sessions_alerted_under_the_old_storage_format_are_not_repeated(
    hass: HomeAssistant, hass_storage: dict, new_window_events: list
) -> None:
    [window] = saved_windows()
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "key": STORAGE_KEY,
        "data": {
            "windows": {
                "|".join(
                    (
                        window.unit_id,
                        window.delivery_date.isoformat(),
                        window.event_id,
                        window.direction,
                        window.start.isoformat(),
                    )
                ): {"end": window.end.isoformat()}
            }
        },
    }

    alerter = await alerter_for(hass)

    assert await alerter.async_announce([window]) == []
    await hass.async_block_till_done()
    assert new_window_events == []
