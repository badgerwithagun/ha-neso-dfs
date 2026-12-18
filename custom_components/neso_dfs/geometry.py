"""Polygon helpers shared by the DNO and DFS zone lookups.

Both NESO files are GeoJSON polygons. The DNO licence areas are in EPSG:27700
eastings and northings, the DFS zones in longitude and latitude; the arithmetic
is the same either way, so it lives here once.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

Point = tuple[float, float]

#: A closed ring of points.
Ring = tuple[Point, ...]

#: An outer ring followed by zero or more holes.
Polygon = tuple[Ring, ...]

Bounds = tuple[float, float, float, float]


def ring_contains(ring: Ring, x: float, y: float) -> bool:
    """Return whether the point is inside ``ring`` by counting crossings.

    Casting a ray east from the point, an odd number of ring edges crosses it
    exactly when the point is inside. The half-open ``>`` comparison treats a
    point level with a vertex consistently.
    """
    inside = False
    previous_x, previous_y = ring[-1]
    for current_x, current_y in ring:
        if (current_y > y) != (previous_y > y):
            crossing = (previous_x - current_x) * (y - current_y) / (
                previous_y - current_y
            ) + current_x
            if x < crossing:
                inside = not inside
        previous_x, previous_y = current_x, current_y
    return inside


def polygon_contains(polygon: Polygon, x: float, y: float) -> bool:
    """Return whether the point is inside the outer ring and outside the holes."""
    return ring_contains(polygon[0], x, y) and not any(
        ring_contains(hole, x, y) for hole in polygon[1:]
    )


def bounds_of(polygons: Sequence[Polygon]) -> Bounds:
    """Return the smallest box that holds every ring."""
    xs = [x for polygon in polygons for ring in polygon for x, _ in ring]
    ys = [y for polygon in polygons for ring in polygon for _, y in ring]
    return min(xs), min(ys), max(xs), max(ys)


def polygons_of(geometry: dict[str, Any]) -> tuple[Polygon, ...]:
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
