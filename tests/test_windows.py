"""Merging accepted half-hours into the windows a household can act on."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.neso_dfs.parsing import parse_half_hour
from custom_components.neso_dfs.windows import build_windows

from .conftest import utilisation_records

LONDON = ZoneInfo("Europe/London")
HILDEBRAND = "HILD-10-Z10"
OCTOPUS = "OCTO-10-Z10"


def half_hours(records: list[dict] | None = None) -> list:
    """Return the saved event day's rows as half-hours."""
    return [parse_half_hour(record) for record in (records or utilisation_records())]


def test_the_saved_event_day_merges_into_one_evening_window() -> None:
    windows = build_windows(half_hours(), HILDEBRAND)

    assert len(windows) == 1
    window = windows[0]
    assert window.direction == "Downwards"
    assert window.event_id == "248"
    assert window.start == datetime(2026, 12, 8, 16, 0, tzinfo=LONDON)
    assert window.end == datetime(2026, 12, 8, 23, 0, tzinfo=LONDON)
    assert window.minimum_price_pence_per_kwh == pytest.approx(16.081)
    assert window.maximum_price_pence_per_kwh == pytest.approx(26.07)


def test_rejected_test_and_other_zone_rows_are_left_out() -> None:
    windows = build_windows(half_hours(), HILDEBRAND)

    assert len(windows) == 1
    assert windows[0].unit_id == HILDEBRAND
    assert windows[0].start.hour == 16


def test_a_gap_between_half_hours_starts_a_second_window() -> None:
    kept = [
        record
        for record in utilisation_records()
        if record["From_Local"] not in {"18:00", "18:30"}
    ]

    windows = build_windows(half_hours(kept), HILDEBRAND)

    assert [
        (window.start.strftime("%H:%M"), window.end.strftime("%H:%M")) for window in windows
    ] == [("16:00", "18:00"), ("19:00", "23:00")]


def test_a_repeated_row_does_not_split_or_duplicate_a_window() -> None:
    records = utilisation_records()
    repeated = [*records, *(record for record in records if record["From_Local"] == "17:00")]

    windows = build_windows(half_hours(repeated), HILDEBRAND)

    assert len(windows) == 1
    assert windows[0].end == datetime(2026, 12, 8, 23, 0, tzinfo=LONDON)


def test_the_comparison_unit_adds_its_price_range_only() -> None:
    windows = build_windows(half_hours(), HILDEBRAND, OCTOPUS)

    window = windows[0]
    assert window.unit_id == HILDEBRAND
    assert window.comparison_unit_id == OCTOPUS
    assert window.comparison_minimum_price_pence_per_kwh == pytest.approx(40.0)
    assert window.comparison_maximum_price_pence_per_kwh == pytest.approx(40.0)


def test_without_a_comparison_unit_no_comparison_is_reported() -> None:
    window = build_windows(half_hours(), HILDEBRAND)[0]

    assert window.comparison_unit_id is None
    assert window.comparison_minimum_price_pence_per_kwh is None


def test_an_unknown_unit_yields_no_windows() -> None:
    assert build_windows(half_hours(), "ACME-01-Z1") == []


def test_a_window_knows_which_moments_it_covers() -> None:
    window = build_windows(half_hours(), HILDEBRAND)[0]

    assert not window.contains(datetime(2026, 12, 8, 15, 59, tzinfo=LONDON))
    assert window.contains(datetime(2026, 12, 8, 16, 0, tzinfo=LONDON))
    assert window.contains(datetime(2026, 12, 8, 22, 59, tzinfo=LONDON))
    assert not window.contains(datetime(2026, 12, 8, 23, 0, tzinfo=LONDON))


def test_a_window_knows_the_price_of_each_half_hour_it_covers() -> None:
    window = build_windows(half_hours(), HILDEBRAND)[0]

    assert window.price_at(datetime(2026, 12, 8, 16, 0, tzinfo=LONDON)) == pytest.approx(
        25.647
    )
    assert window.price_at(datetime(2026, 12, 8, 16, 29, tzinfo=LONDON)) == window.price_at(
        datetime(2026, 12, 8, 16, 0, tzinfo=LONDON)
    )
    assert window.price_at(datetime(2026, 12, 8, 15, 59, tzinfo=LONDON)) is None
    assert window.price_at(datetime(2026, 12, 8, 23, 0, tzinfo=LONDON)) is None


def test_a_windows_boundaries_are_every_half_hour_edge() -> None:
    window = build_windows(half_hours(), HILDEBRAND)[0]

    boundaries = window.boundaries()

    assert boundaries[0] == window.start
    assert boundaries[-1] == window.end
    assert len(boundaries) == 15, "fourteen half-hours share thirteen inner edges"
