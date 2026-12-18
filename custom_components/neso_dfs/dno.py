"""Which GB distribution network operator covers a postcode or a position.

NESO publishes the fourteen DNO licence areas as polygons in EPSG:27700, the
Ordnance Survey grid, and postcodes.io returns a postcode's eastings and
northings on that same grid. Nothing needs reprojecting: the point a postcode
resolves to drops straight into the polygon test. A latitude and longitude are
resolved to their nearest postcode first, so they are only as exact as that
postcode's centroid.

Both the data portal and postcodes.io are public and need no key.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from aiohttp import ClientError, ClientSession, ClientTimeout

_LOGGER = logging.getLogger(__name__)

DATA_PORTAL_URL = "https://api.neso.energy/api/3/action/package_show"

#: The NESO data portal package holding the fourteen DNO licence areas.
BOUNDARIES_PACKAGE_ID = "gis-boundaries-for-gb-dno-license-areas"

POSTCODES_URL = "https://api.postcodes.io/postcodes"

REQUEST_TIMEOUT_SECONDS = 30

#: The postcodes.io countries the GB DNO licence areas cover.
GB_COUNTRIES = frozenset({"England", "Scotland", "Wales"})

Point = tuple[float, float]

#: A ring of OSGB eastings and northings.
Ring = tuple[Point, ...]

#: An outer ring followed by zero or more holes.
Polygon = tuple[Ring, ...]

Bounds = tuple[float, float, float, float]


class DnoLookupError(Exception):
    """Raised when a postcode or position cannot be resolved to a licence area."""


@dataclass(frozen=True, slots=True)
class DistributionNetwork:
    """One of the fourteen distribution network operators in Great Britain."""

    dno_id: int
    gsp_group: str
    operator: str
    operator_name: str
    area: str

    def as_dict(self) -> dict[str, Any]:
        """Return the network as a service response."""
        return {
            "dno_id": self.dno_id,
            "gsp_group": self.gsp_group,
            "operator": self.operator,
            "operator_name": self.operator_name,
            "area": self.area,
        }


@dataclass(frozen=True, slots=True)
class DnoMatch:
    """A resolved licence area and the postcode the lookup landed on."""

    network: DistributionNetwork
    postcode: str

    def as_dict(self) -> dict[str, Any]:
        """Return the match as a service response."""
        return {**self.network.as_dict(), "postcode": self.postcode}


@dataclass(frozen=True, slots=True)
class LicenceArea:
    """One licence area's polygons, in OSGB eastings and northings."""

    network: DistributionNetwork
    polygons: tuple[Polygon, ...]
    bounds: Bounds

    def contains(self, easting: float, northing: float) -> bool:
        """Return whether the point falls inside this licence area."""
        west, south, east, north = self.bounds
        if not (west <= easting <= east and south <= northing <= north):
            return False
        return any(_polygon_contains(polygon, easting, northing) for polygon in self.polygons)


def _ring_contains(ring: Ring, easting: float, northing: float) -> bool:
    """Return whether the point is inside ``ring`` by counting crossings.

    Casting a ray east from the point, an odd number of ring edges crosses it
    exactly when the point is inside. The half-open ``>`` comparison treats a
    point level with a vertex consistently.
    """
    inside = False
    previous_easting, previous_northing = ring[-1]
    for current_easting, current_northing in ring:
        if (current_northing > northing) != (previous_northing > northing):
            crossing = (previous_easting - current_easting) * (northing - current_northing) / (
                previous_northing - current_northing
            ) + current_easting
            if easting < crossing:
                inside = not inside
        previous_easting, previous_northing = current_easting, current_northing
    return inside


def _polygon_contains(polygon: Polygon, easting: float, northing: float) -> bool:
    """Return whether the point is inside the outer ring and outside the holes."""
    return _ring_contains(polygon[0], easting, northing) and not any(
        _ring_contains(hole, easting, northing) for hole in polygon[1:]
    )


def _bounds_of(polygons: Sequence[Polygon]) -> Bounds:
    """Return the smallest box that holds every ring."""
    eastings = [easting for polygon in polygons for ring in polygon for easting, _ in ring]
    northings = [northing for polygon in polygons for ring in polygon for _, northing in ring]
    return min(eastings), min(northings), max(eastings), max(northings)


class DnoBoundaries:
    """The fourteen licence-area polygons, ready to test points against."""

    def __init__(self, areas: Sequence[LicenceArea]) -> None:
        """Store the parsed licence areas."""
        self._areas = tuple(areas)

    @classmethod
    def from_geojson(cls, payload: dict[str, Any]) -> DnoBoundaries:
        """Build the boundaries from NESO's GeoJSON feature collection."""
        features = payload.get("features")
        if not isinstance(features, list) or not features:
            raise DnoLookupError("NESO boundaries file has no features")
        return cls([_area_from_feature(feature) for feature in features])

    def lookup(self, easting: float, northing: float) -> DistributionNetwork:
        """Return the licence area covering the point, wherever it is."""
        for area in self._areas:
            if area.contains(easting, northing):
                return area.network
        raise DnoLookupError(
            f"No DNO licence area covers easting {easting}, northing {northing}; "
            "the point may be outside Great Britain"
        )


def _area_from_feature(feature: dict[str, Any]) -> LicenceArea:
    """Return one GeoJSON feature as a licence area."""
    properties = feature.get("properties") or {}
    geometry = feature.get("geometry") or {}
    polygons = _polygons_of(geometry)
    if not polygons:
        raise DnoLookupError(f"NESO licence area {properties.get('ID')!r} has no polygons")

    try:
        network = DistributionNetwork(
            dno_id=int(properties["ID"]),
            gsp_group=str(properties["Name"]),
            operator=str(properties["DNO"]),
            operator_name=str(properties["DNO_Full"]),
            area=str(properties["Area"]),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise DnoLookupError(
            f"NESO licence area has an unexpected shape: {properties!r}"
        ) from error
    return LicenceArea(network=network, polygons=polygons, bounds=_bounds_of(polygons))


def _polygons_of(geometry: dict[str, Any]) -> tuple[Polygon, ...]:
    """Return a Polygon or MultiPolygon geometry as polygons of rings."""
    coordinates = geometry.get("coordinates") or []
    if geometry.get("type") == "Polygon":
        coordinates = [coordinates]
    elif geometry.get("type") != "MultiPolygon":
        return ()

    return tuple(
        tuple(tuple((float(x), float(y)) for x, y in ring) for ring in polygon)
        for polygon in coordinates
    )


def _geojson_url(package: dict[str, Any]) -> str:
    """Return the newest GeoJSON resource in the NESO boundaries package."""
    resources = (package.get("result") or {}).get("resources") or []
    geojson = [
        resource
        for resource in resources
        if str(resource.get("format", "")).upper() == "GEOJSON" and resource.get("url")
    ]
    if not geojson:
        raise DnoLookupError(
            "The NESO DNO boundaries package has no GeoJSON resource; it may have changed"
        )
    newest = max(geojson, key=lambda resource: str(resource.get("last_modified") or ""))
    return str(newest["url"])


class DnoLookupClient:
    """Resolve postcodes and positions to the DNO that covers them."""

    def __init__(self, session: ClientSession) -> None:
        """Store the shared HTTP session."""
        self._session = session
        self._boundaries: DnoBoundaries | None = None

    async def async_lookup_postcode(self, postcode: str) -> DnoMatch:
        """Resolve a UK postcode to its distribution network operator."""
        record = await self._async_postcode(postcode)
        return DnoMatch(await self._async_network(record), str(record["postcode"]))

    async def async_lookup_position(self, latitude: float, longitude: float) -> DnoMatch:
        """Resolve a position to the network covering its nearest postcode."""
        record = await self._async_nearest_postcode(latitude, longitude)
        return DnoMatch(await self._async_network(record), str(record["postcode"]))

    async def async_boundaries(self) -> DnoBoundaries:
        """Read the licence-area polygons, once, and keep them."""
        if self._boundaries is None:
            self._boundaries = await self._async_fetch_boundaries()
        return self._boundaries

    async def _async_network(self, record: dict[str, Any]) -> DistributionNetwork:
        """Return the network covering the point a postcode record carries."""
        country = record.get("country")
        if country not in GB_COUNTRIES:
            raise DnoLookupError(
                f"{record.get('postcode')} is in {country or 'an unknown country'}, "
                "outside the GB DNO licence areas"
            )
        easting = record.get("eastings")
        northing = record.get("northings")
        if not isinstance(easting, int) or not isinstance(northing, int):
            raise DnoLookupError(
                f"postcodes.io gave no grid reference for {record.get('postcode')}"
            )
        return (await self.async_boundaries()).lookup(easting, northing)

    async def _async_fetch_boundaries(self) -> DnoBoundaries:
        """Read the boundaries package and the GeoJSON file it links to."""
        package = await self._async_get_json(f"{DATA_PORTAL_URL}?id={BOUNDARIES_PACKAGE_ID}")
        _LOGGER.debug("Reading the NESO DNO boundaries from %s", _geojson_url(package))
        return DnoBoundaries.from_geojson(await self._async_get_json(_geojson_url(package)))

    async def _async_postcode(self, postcode: str) -> dict[str, Any]:
        """Return the postcodes.io record for one postcode."""
        cleaned = postcode.replace(" ", "").upper()
        if not cleaned:
            raise DnoLookupError("No postcode was given")
        payload = await self._async_get_json(f"{POSTCODES_URL}/{quote(cleaned)}")
        record = payload.get("result")
        if not isinstance(record, dict) or not record.get("postcode"):
            raise DnoLookupError(f"postcodes.io does not know the postcode {postcode!r}")
        return record

    async def _async_nearest_postcode(
        self, latitude: float, longitude: float
    ) -> dict[str, Any]:
        """Return the postcodes.io record for the postcode nearest a position."""
        payload = await self._async_get_json(
            f"{POSTCODES_URL}?lon={longitude}&lat={latitude}&limit=1"
        )
        results = payload.get("result") or []
        if not results:
            raise DnoLookupError(
                f"No postcode lies near latitude {latitude}, longitude {longitude}"
            )
        return results[0]

    async def _async_get_json(self, url: str) -> dict[str, Any]:
        """GET ``url`` and return its JSON body, or report why not."""
        try:
            async with self._session.get(
                url, timeout=ClientTimeout(total=REQUEST_TIMEOUT_SECONDS)
            ) as response:
                payload = await response.json(content_type=None)
                status = response.status
        except (ClientError, TimeoutError) as error:
            raise DnoLookupError(f"Could not read {url}: {error}") from error

        if status != 200:
            detail = payload.get("error") if isinstance(payload, dict) else None
            reason = detail or str(payload)[:200]
            raise DnoLookupError(f"{url} returned HTTP {status}: {reason}")
        if not isinstance(payload, dict):
            raise DnoLookupError(f"{url} returned an unexpected body: {str(payload)[:200]}")
        return payload
