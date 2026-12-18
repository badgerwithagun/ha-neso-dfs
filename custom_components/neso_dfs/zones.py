"""Which Demand Flexibility Service zone covers a position.

NESO publishes the twelve DFS zones as a zipped GeoJSON file on the DFS
service page. Its coordinates are plain longitude and latitude (CRS84), the
same pair Home Assistant keeps as the home location, so a position is tested
against the polygons directly — no postcode lookup and no projection.
"""

from __future__ import annotations

import io
import json
import logging
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from .geometry import Bounds, Polygon, bounds_of, polygon_contains, polygons_of

_LOGGER = logging.getLogger(__name__)

#: "DFS 12 Zones GeoJson Map" on the DFS service page, which downloads as a
#: zip holding ``12_Zones_DFS.geojson``.
DFS_ZONES_URL = "https://www.neso.energy/document/376656/download"

REQUEST_TIMEOUT_SECONDS = 30

#: postcodes.io turns a postcode into its centroid; only the fallback asks
#: for one, when the home location is in no zone.
POSTCODE_URL = "https://api.postcodes.io/postcodes/{postcode}"

#: www.neso.energy refuses a bare aiohttp user agent with HTTP 403.
HEADERS = {"User-Agent": "HomeAssistant"}


class DfsZoneError(Exception):
    """Raised when a position cannot be resolved to a single DFS zone."""


class PostcodeError(DfsZoneError):
    """Raised when a postcode cannot be turned into a position."""


@dataclass(frozen=True, slots=True)
class ZoneArea:
    """One DFS zone's polygons, in longitude and latitude."""

    zone: int
    polygons: tuple[Polygon, ...]
    bounds: Bounds

    def contains(self, longitude: float, latitude: float) -> bool:
        """Return whether the position falls inside this zone."""
        west, south, east, north = self.bounds
        if not (west <= longitude <= east and south <= latitude <= north):
            return False
        return any(polygon_contains(polygon, longitude, latitude) for polygon in self.polygons)


class DfsZones:
    """The twelve DFS zone polygons, ready to test positions against."""

    def __init__(self, areas: Sequence[ZoneArea]) -> None:
        """Store the parsed zones."""
        self._areas = tuple(areas)

    @property
    def count(self) -> int:
        """Return how many zones were parsed."""
        return len(self._areas)

    @classmethod
    def from_geojson(cls, payload: dict[str, Any]) -> DfsZones:
        """Build the zones from NESO's GeoJSON feature collection."""
        features = payload.get("features")
        if not isinstance(features, list) or not features:
            raise DfsZoneError("NESO DFS zones file has no features")
        return cls([_area_from_feature(feature) for feature in features])

    def zone_at(self, latitude: float, longitude: float) -> int:
        """Return the zone covering the position, if exactly one does."""
        zones = [
            area.zone
            for area in self._areas
            if area.contains(longitude=longitude, latitude=latitude)
        ]
        if len(zones) == 1:
            return zones[0]
        if not zones:
            raise DfsZoneError(
                f"No DFS zone covers latitude {latitude}, longitude {longitude}; "
                "the position may be outside Great Britain"
            )
        raise DfsZoneError(
            f"Latitude {latitude}, longitude {longitude} falls in more than one DFS "
            f"zone: {sorted(zones)}"
        )


def _area_from_feature(feature: dict[str, Any]) -> ZoneArea:
    """Return one GeoJSON feature as a zone."""
    properties = feature.get("properties") or {}
    polygons = polygons_of(feature.get("geometry") or {})
    if not polygons:
        raise DfsZoneError(f"NESO DFS zone {properties.get('Region')!r} has no polygons")

    try:
        zone = int(properties["Region"])
    except (KeyError, TypeError, ValueError) as error:
        raise DfsZoneError(f"NESO DFS zone has an unexpected shape: {properties!r}") from error
    return ZoneArea(zone=zone, polygons=polygons, bounds=bounds_of(polygons))


def normalise_postcode(postcode: str) -> str:
    """Return the postcode the way postcodes.io wants it: no spaces, upper case."""
    return "".join(postcode.split()).upper()


async def async_fetch_position(session: ClientSession, postcode: str) -> tuple[float, float]:
    """Return the latitude and longitude of a postcode, or raise PostcodeError."""
    cleaned = normalise_postcode(postcode)
    if not cleaned:
        raise PostcodeError("No postcode was entered")
    try:
        async with session.get(
            POSTCODE_URL.format(postcode=cleaned),
            timeout=ClientTimeout(total=REQUEST_TIMEOUT_SECONDS),
        ) as response:
            if response.status == 404:
                raise PostcodeError(f"Postcode {postcode.strip()!r} was not found")
            if response.status != 200:
                raise PostcodeError(f"postcodes.io returned HTTP {response.status}")
            payload = await response.json()
    except (ClientError, TimeoutError) as error:
        raise PostcodeError(
            f"Could not look up postcode {postcode.strip()!r}: {error}"
        ) from error

    try:
        result = payload["result"]
        return float(result["latitude"]), float(result["longitude"])
    except (KeyError, TypeError, ValueError) as error:
        raise PostcodeError(
            f"postcodes.io gave no position for {postcode.strip()!r}"
        ) from error


async def async_fetch_zones(session: ClientSession) -> DfsZones:
    """Read the DFS zones from the zipped download NESO serves."""
    _LOGGER.debug("Reading the DFS zones from %s", DFS_ZONES_URL)
    try:
        async with session.get(
            DFS_ZONES_URL,
            headers=HEADERS,
            timeout=ClientTimeout(total=REQUEST_TIMEOUT_SECONDS),
        ) as response:
            if response.status != 200:
                raise DfsZoneError(
                    f"NESO returned HTTP {response.status} for the DFS zones file"
                )
            archive = await response.read()
    except (ClientError, TimeoutError) as error:
        raise DfsZoneError(f"Could not read the DFS zones file: {error}") from error

    zones = DfsZones.from_geojson(_zones_geojson(archive))
    _LOGGER.debug("Read %d DFS zones from NESO", zones.count)
    return zones


def _zones_geojson(archive: bytes) -> dict[str, Any]:
    """Return the GeoJSON out of the zip NESO serves."""
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            names = [name for name in bundle.namelist() if name.lower().endswith(".geojson")]
            if not names:
                raise DfsZoneError("NESO's DFS zones download holds no GeoJSON file")
            payload = json.loads(bundle.read(names[0]))
    except zipfile.BadZipFile as error:
        raise DfsZoneError("NESO's DFS zones download is not a zip file") from error
    except json.JSONDecodeError as error:
        raise DfsZoneError("NESO's DFS zones file is not valid JSON") from error

    if not isinstance(payload, dict):
        raise DfsZoneError("NESO's DFS zones file is not a feature collection")
    return payload
