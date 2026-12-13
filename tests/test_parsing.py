"""Parsing of NESO records, which arrive entirely as strings."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.neso_dfs.model import NesoDataError
from custom_components.neso_dfs.parsing import (
    parse_half_hour,
    parse_records,
    parse_service_requirement,
    parse_submission_time,
    parse_zonal_caps,
    zone_of_unit,
)

from .conftest import requirement_records, utilisation_records

LONDON = ZoneInfo("Europe/London")


def test_half_hour_strings_become_typed_values() -> None:
    accepted = parse_half_hour(utilisation_records()[0])

    assert accepted.delivery_date == date(2026, 12, 8)
    assert accepted.start == datetime(2026, 12, 8, 16, 0, tzinfo=LONDON)
    assert accepted.end == datetime(2026, 12, 8, 16, 30, tzinfo=LONDON)
    assert accepted.zone == 10
    assert accepted.price_pence_per_kwh == pytest.approx(25.647)
    assert accepted.procured_megawatts == pytest.approx(1.1)
    assert accepted.event_id == "248"
    assert accepted.status == "Accepted"


def test_half_hour_ending_at_midnight_ends_on_the_next_day() -> None:
    record = utilisation_records()[0] | {"From_Local": "23:30", "To_Local": "00:00"}

    last_of_the_day = parse_half_hour(record)

    assert last_of_the_day.end == datetime(2026, 12, 9, 0, 0, tzinfo=LONDON)


def test_a_summer_half_hour_keeps_its_british_summer_time_offset() -> None:
    """NESO's From_Local is the London clock, an hour ahead of From_UTC in summer."""
    record = utilisation_records()[0] | {
        "Delivery Date": "2026-04-14",
        "From_Local": "20:00",
        "To_Local": "20:30",
        "From_UTC": "19:00",
        "To_UTC": "19:30",
    }

    summer = parse_half_hour(record)

    assert summer.start.utcoffset() == timedelta(hours=1)
    assert summer.start.astimezone(UTC).strftime("%H:%M") == record["From_UTC"]
    assert summer.end.astimezone(UTC).strftime("%H:%M") == record["To_UTC"]


def test_a_renamed_column_is_reported_with_its_name() -> None:
    record = {key: value for key, value in utilisation_records()[0].items() if key != "Zone"}

    with pytest.raises(NesoDataError, match="'Zone'"):
        parse_half_hour(record)


def test_an_emptied_column_is_reported_with_its_name() -> None:
    record = utilisation_records()[0] | {"Utilisation Price GBP per MWh": ""}

    with pytest.raises(NesoDataError, match="Utilisation Price GBP per MWh"):
        parse_half_hour(record)


@pytest.mark.parametrize("raw", ["08/12/2026 12:00", "08-12-2026 12:00"])
def test_both_published_bid_deadline_formats_parse_to_the_same_time(raw: str) -> None:
    assert parse_submission_time(raw) == datetime(2026, 12, 8, 12, 0, tzinfo=LONDON)


def test_an_unrecognised_bid_deadline_is_reported() -> None:
    with pytest.raises(NesoDataError, match="Bid deadline"):
        parse_submission_time("Thursday lunchtime")


def test_service_requirement_carries_its_caps_and_eligibility() -> None:
    requirement = parse_service_requirement(requirement_records()[0])

    assert requirement.cap_for_zone(10) == pytest.approx(500)
    assert requirement.cap_for_zone(1) == 0
    assert requirement.bid_deadline == datetime(2026, 12, 8, 12, 0, tzinfo=LONDON)
    assert requirement.allows_participant("Hildebrand Technology Limited")
    assert not requirement.allows_participant("BRITISH GAS")


def test_a_requirement_with_no_eligibility_list_is_open_to_everyone() -> None:
    record = requirement_records()[0] | {"Participant Bids Eligible": ""}

    assert parse_service_requirement(record).allows_participant("ANYONE")


def test_zonal_caps_are_read_per_zone() -> None:
    assert parse_zonal_caps("Z1:500, Z10:250.5") == {1: 500.0, 10: 250.5}
    assert parse_zonal_caps(None) == {}


def test_an_unreadable_cap_list_is_reported() -> None:
    with pytest.raises(NesoDataError, match="Zonal Cap"):
        parse_zonal_caps("everywhere")


@pytest.mark.parametrize(
    ("unit_id", "zone"), [("HILD-10-Z10", 10), ("OCTO-10-Z10", 10), ("HILD-09-Z9", 9)]
)
def test_the_zone_comes_from_the_unit_id(unit_id: str, zone: int) -> None:
    assert zone_of_unit(unit_id) == zone


@pytest.mark.parametrize("unit_id", ["HILD-10", "hildebrand", "", "HILD-10-Z"])
def test_a_malformed_unit_id_is_rejected(unit_id: str) -> None:
    with pytest.raises(NesoDataError):
        zone_of_unit(unit_id)


def test_one_unreadable_row_is_dropped_and_the_rest_parse() -> None:
    readable = utilisation_records()

    parsed = parse_records(
        [*readable, {"Delivery Date": "2026-12-08"}], parse_half_hour, "utilisation report"
    )

    assert len(parsed) == len(readable)


def test_a_dataset_that_cannot_be_read_at_all_is_reported() -> None:
    with pytest.raises(NesoDataError, match="None of the 2"):
        parse_records([{"a": 1}, {"b": 2}], parse_half_hour, "utilisation report")


def test_a_non_numeric_price_is_reported() -> None:
    record = utilisation_records()[0] | {"Utilisation Price GBP per MWh": "free"}

    with pytest.raises(NesoDataError, match="is not a number"):
        parse_half_hour(record)


def test_an_unrecognised_delivery_date_is_reported() -> None:
    record = utilisation_records()[0] | {"Delivery Date": "the eighth"}

    with pytest.raises(NesoDataError, match="is not a recognised date"):
        parse_half_hour(record)


def test_an_unrecognised_half_hour_boundary_is_reported() -> None:
    record = utilisation_records()[0] | {"From_Local": "teatime"}

    with pytest.raises(NesoDataError, match="is not a recognised time"):
        parse_half_hour(record)


def test_a_requirement_without_a_bid_deadline_still_parses() -> None:
    record = requirement_records()[0] | {"DFS Submission Time_Local": ""}

    assert parse_service_requirement(record).bid_deadline is None
