"""The catalogue of units NESO has published."""

from __future__ import annotations

import pytest

from custom_components.neso_dfs.model import NesoDataError
from custom_components.neso_dfs.parsing import parse_records
from custom_components.neso_dfs.units import (
    parse_unit,
    unit_by_id,
    units_in_zone,
    zones_of,
)

from .conftest import load_response


def catalogue() -> list:
    """Return the saved unit catalogue."""
    records = load_response("units.json")["result"]["records"]
    return parse_records(records, parse_unit, "DFS unit")


def test_every_published_unit_is_read() -> None:
    units = catalogue()

    assert len(units) == 140
    assert zones_of(units) == list(range(1, 13))


def test_a_zone_offers_the_providers_that_bid_in_it() -> None:
    zone_ten = units_in_zone(catalogue(), 10)

    assert [unit.unit_id for unit in zone_ten] == [
        "AXLE-01-Z10",
        "BRYT-03-Z10",
        "DRAX-08-Z10",
        "ELMI-10-Z10",
        "EQUI-10-Z10",
        "GRIDI-10-Z10",
        "HILD-10-Z10",
        "INFI-14-Z10",
        "OAKT-08-Z10",
        "OCTO-10-Z10",
    ]


def test_the_middle_number_of_a_unit_id_is_not_the_zone() -> None:
    zone_ten = {unit.unit_id for unit in units_in_zone(catalogue(), 10)}

    assert {"AXLE-01-Z10", "INFI-14-Z10"} <= zone_ten


def test_a_unit_reads_as_its_provider_and_id() -> None:
    hildebrand = unit_by_id(catalogue(), "HILD-10-Z10")

    assert hildebrand is not None
    assert hildebrand.participant == "HILDEBRAND TECHNOLOGY LIMITED"
    assert hildebrand.zone == 10
    assert hildebrand.label == "HILDEBRAND TECHNOLOGY LIMITED (HILD-10-Z10)"


def test_a_unit_that_does_not_exist_is_not_invented() -> None:
    assert unit_by_id(catalogue(), "ACME-01-Z1") is None


def test_an_incomplete_unit_row_is_reported() -> None:
    with pytest.raises(NesoDataError, match="Registered DFS Participant"):
        parse_unit({"DFS Unit ID": "HILD-10-Z10", "Zone": "10"})
