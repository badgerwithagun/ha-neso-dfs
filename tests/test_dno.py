"""Resolving a postcode or a position to its distribution network operator."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.neso_dfs.dno import (
    DnoBoundaries,
    DnoLookupClient,
    DnoLookupError,
)

from .conftest import DNO_OLDER_BOUNDARIES_URL, DNO_PACKAGE_URL, load_response

POSTCODE_URL = "https://api.postcodes.io/postcodes/E16AN"
REVERSE_URL = "https://api.postcodes.io/postcodes?lon=-0.12&lat=51.5&limit=1"

#: The fixtures put UKPN (id 12) in eastings 0-100 (with a hole at 40-60) and
#: ENWL (id 16) in eastings 200-300, both northings 0-100.
LONDON_GRID = {"postcode": "E1 6AN", "country": "England", "eastings": 10, "northings": 10}
ENWL_GRID = {"postcode": "M1 1AE", "country": "England", "eastings": 250, "northings": 50}
NORTHERN_IRELAND_GRID = {
    "postcode": "BT1 5GS",
    "country": "Northern Ireland",
    "eastings": 240,
    "northings": 50,
}


def boundaries() -> DnoBoundaries:
    """Return the small two-area boundary set from the fixtures."""
    return DnoBoundaries.from_geojson(load_response("dno_boundaries.json"))


def client_for(hass: HomeAssistant) -> DnoLookupClient:
    """Return a lookup client on Home Assistant's shared session."""
    return DnoLookupClient(async_get_clientsession(hass))


def test_a_point_inside_a_licence_area_resolves_to_its_operator() -> None:
    assert boundaries().lookup(10, 10).as_dict() == {
        "dno_id": 12,
        "gsp_group": "_C",
        "operator": "UKPN",
        "operator_name": "UK Power Networks",
        "area": "London",
    }


def test_a_polygon_licence_area_is_read_as_well_as_a_multipolygon_one() -> None:
    assert boundaries().lookup(250, 50).dno_id == 16


def test_a_point_in_a_hole_is_not_in_the_licence_area() -> None:
    with pytest.raises(DnoLookupError, match="No DNO licence area"):
        boundaries().lookup(50, 50)


def test_a_point_outside_every_area_is_reported_as_such() -> None:
    with pytest.raises(DnoLookupError, match="outside Great Britain"):
        boundaries().lookup(150, 50)


def test_a_boundaries_file_without_features_is_reported() -> None:
    with pytest.raises(DnoLookupError, match="no features"):
        DnoBoundaries.from_geojson({"type": "FeatureCollection", "features": []})


def test_a_feature_with_other_properties_is_reported() -> None:
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"ID": 12},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
                },
            }
        ],
    }
    with pytest.raises(DnoLookupError, match="unexpected shape"):
        DnoBoundaries.from_geojson(payload)


async def test_a_postcode_resolves_through_its_grid_reference(
    hass: HomeAssistant, aioclient_mock, dno_api
) -> None:
    aioclient_mock.get(POSTCODE_URL, json={"status": 200, "result": LONDON_GRID})

    match = await client_for(hass).async_lookup_postcode("e1 6an")

    assert match.postcode == "E1 6AN"
    assert match.network.dno_id == 12
    assert match.as_dict()["area"] == "London"


async def test_the_newest_geojson_in_the_package_is_the_one_read(
    hass: HomeAssistant, aioclient_mock, dno_api
) -> None:
    aioclient_mock.get(POSTCODE_URL, json={"status": 200, "result": LONDON_GRID})

    await client_for(hass).async_lookup_postcode("E16AN")

    requested = [str(call[1]) for call in aioclient_mock.mock_calls]
    assert DNO_OLDER_BOUNDARIES_URL not in requested


async def test_the_boundaries_are_downloaded_once_for_many_lookups(
    hass: HomeAssistant, aioclient_mock, dno_api
) -> None:
    aioclient_mock.get(POSTCODE_URL, json={"status": 200, "result": LONDON_GRID})
    client = client_for(hass)

    await client.async_lookup_postcode("E16AN")
    await client.async_lookup_postcode("E16AN")

    assert [str(call[1]) for call in aioclient_mock.mock_calls].count(DNO_PACKAGE_URL) == 1


async def test_an_unknown_postcode_is_reported(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(
        POSTCODE_URL, status=404, json={"status": 404, "error": "Postcode not found"}
    )

    with pytest.raises(DnoLookupError, match="Postcode not found"):
        await client_for(hass).async_lookup_postcode("E16AN")


async def test_an_empty_postcode_is_reported_without_a_request(
    hass: HomeAssistant, aioclient_mock
) -> None:
    with pytest.raises(DnoLookupError, match="No postcode"):
        await client_for(hass).async_lookup_postcode("   ")

    assert aioclient_mock.call_count == 0


async def test_a_northern_ireland_postcode_has_no_gb_dno_and_needs_no_boundaries(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(POSTCODE_URL, json={"status": 200, "result": NORTHERN_IRELAND_GRID})

    with pytest.raises(DnoLookupError, match="Northern Ireland"):
        await client_for(hass).async_lookup_postcode("E16AN")

    assert [str(call[1]) for call in aioclient_mock.mock_calls] == [POSTCODE_URL]


async def test_a_position_resolves_through_its_nearest_postcode(
    hass: HomeAssistant, aioclient_mock, dno_api
) -> None:
    aioclient_mock.get(REVERSE_URL, json={"status": 200, "result": [ENWL_GRID]})

    match = await client_for(hass).async_lookup_position(51.5, -0.12)

    assert match.postcode == "M1 1AE"
    assert match.network.dno_id == 16


async def test_a_position_with_no_postcode_nearby_is_reported(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(REVERSE_URL, json={"status": 200, "result": None})

    with pytest.raises(DnoLookupError, match="No postcode lies near"):
        await client_for(hass).async_lookup_position(51.5, -0.12)


async def test_a_package_with_no_geojson_resource_is_reported(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(
        DNO_PACKAGE_URL,
        json={"success": True, "result": {"resources": [{"format": "ZIP", "url": "zip"}]}},
    )
    aioclient_mock.get(POSTCODE_URL, json={"status": 200, "result": LONDON_GRID})

    with pytest.raises(DnoLookupError, match="no GeoJSON resource"):
        await client_for(hass).async_lookup_postcode("E16AN")


async def test_a_point_without_a_grid_reference_is_reported(
    hass: HomeAssistant, aioclient_mock, dno_api
) -> None:
    aioclient_mock.get(
        POSTCODE_URL, json={"status": 200, "result": {**LONDON_GRID, "eastings": None}}
    )

    with pytest.raises(DnoLookupError, match="no grid reference"):
        await client_for(hass).async_lookup_postcode("E16AN")
