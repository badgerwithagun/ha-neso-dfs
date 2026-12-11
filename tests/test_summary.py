"""The one line an alert carries."""

from __future__ import annotations

from custom_components.neso_dfs.parsing import parse_half_hour
from custom_components.neso_dfs.summary import format_price_range, summarise_window
from custom_components.neso_dfs.windows import build_windows

from .conftest import utilisation_records


def saved_window():
    """Return the window built from the saved event day."""
    return build_windows(
        [parse_half_hour(record) for record in utilisation_records()], "HILD-10-Z10"
    )[0]


def test_a_new_window_reads_as_a_session_to_join() -> None:
    assert summarise_window(saved_window()) == (
        "DFS reduce session (zone 10) Tue 8 Dec 16:00–23:00, "
        "16.1–26.1p/kWh. Check the Uswitch app to join."
    )


def test_an_extended_window_says_so() -> None:
    assert "session extended (zone 10)" in summarise_window(saved_window(), is_update=True)


def test_a_flat_price_is_not_written_as_a_range() -> None:
    assert format_price_range(16.1, 16.1) == "16.1p/kWh"
    assert format_price_range(16.1, 26.1) == "16.1–26.1p/kWh"
