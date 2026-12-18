"""Resolving a position, or a postcode, to its Demand Flexibility Service zone."""

from __future__ import annotations

import io
import zipfile

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.neso_dfs.zones import (
    POSTCODE_URL,
    DfsZoneError,
    DfsZones,
    PostcodeError,
    async_fetch_position,
    async_fetch_zones,
    normalise_postcode,
)

from .conftest import DFS_ZONES_URL, load_response

#: The fixture puts zone 1 at longitude -1..1, zone 2 at longitude 1..3 and
#: zone 10 at longitude 3..5, all latitude 51..53.


def zones() -> DfsZones:
    """Return the two-zone boundary set from the fixture."""
    return DfsZones.from_geojson(load_response("dfs_zones.geojson"))


def test_a_position_inside_a_zone_resolves_to_it() -> None:
    assert zones().zone_at(latitude=52.0, longitude=0.0) == 1


def test_a_position_in_the_other_zone_resolves_to_that_one() -> None:
    assert zones().zone_at(latitude=52.0, longitude=2.0) == 2


def test_a_position_outside_every_zone_is_reported() -> None:
    with pytest.raises(DfsZoneError, match="No DFS zone covers"):
        zones().zone_at(latitude=52.0, longitude=-5.0)


def test_a_zones_file_without_features_is_reported() -> None:
    with pytest.raises(DfsZoneError, match="no features"):
        DfsZones.from_geojson({"type": "FeatureCollection", "features": []})


def test_a_feature_with_other_properties_is_reported() -> None:
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"Zone": 1},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[0, 50], [1, 50], [1, 51], [0, 51], [0, 50]]],
                },
            }
        ],
    }
    with pytest.raises(DfsZoneError, match="unexpected shape"):
        DfsZones.from_geojson(payload)


async def test_the_zones_are_read_out_of_nesos_zip_download(
    hass: HomeAssistant, zones_api
) -> None:
    fetched = await async_fetch_zones(async_get_clientsession(hass))

    assert fetched.zone_at(latitude=52.0, longitude=0.0) == 1


async def test_a_download_without_a_geojson_file_is_reported(
    hass: HomeAssistant, aioclient_mock
) -> None:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("notes.txt", "not the zones")
    aioclient_mock.get(DFS_ZONES_URL, content=archive.getvalue())

    with pytest.raises(DfsZoneError, match="no GeoJSON file"):
        await async_fetch_zones(async_get_clientsession(hass))


async def test_a_download_that_is_not_a_zip_is_reported(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(DFS_ZONES_URL, content=b"this is not a zip")

    with pytest.raises(DfsZoneError, match="not a zip file"):
        await async_fetch_zones(async_get_clientsession(hass))


async def test_a_server_error_on_the_zones_download_is_reported(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(DFS_ZONES_URL, status=503, text="unavailable")

    with pytest.raises(DfsZoneError, match="503"):
        await async_fetch_zones(async_get_clientsession(hass))


def test_a_postcode_is_stripped_of_spaces_and_case() -> None:
    assert normalise_postcode(" sw1a 1aa ") == "SW1A1AA"


async def test_a_postcode_resolves_to_its_position(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(
        POSTCODE_URL.format(postcode="SW1A1AA"),
        json={"status": 200, "result": {"latitude": 51.501, "longitude": -0.141}},
    )

    position = await async_fetch_position(async_get_clientsession(hass), "SW1A 1AA")

    assert position == (51.501, -0.141)


async def test_an_unknown_postcode_is_reported(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(
        POSTCODE_URL.format(postcode="ZZ999ZZ"), status=404, json={"status": 404}
    )

    with pytest.raises(PostcodeError, match="not found"):
        await async_fetch_position(async_get_clientsession(hass), "ZZ99 9ZZ")


async def test_a_postcode_reply_without_a_position_is_reported(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(
        POSTCODE_URL.format(postcode="SW1A1AA"), json={"status": 200, "result": {}}
    )

    with pytest.raises(PostcodeError, match="no position"):
        await async_fetch_position(async_get_clientsession(hass), "SW1A 1AA")
