"""Shared fixtures for the NESO DFS tests."""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any

import pytest
from homeassistant.core import Event, HomeAssistant, callback
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.neso_dfs.const import (
    CONF_COMPARISON_UNIT_ID,
    CONF_PARTICIPANT_NAME,
    CONF_UNIT_ID,
    CONF_ZONE,
    DEFAULT_COMPARISON_UNIT_ID,
    DEFAULT_PARTICIPANT_NAME,
    DEFAULT_UNIT_ID,
    DOMAIN,
    EVENT_NEW_WINDOW,
)

FIXTURE_DIRECTORY = Path(__file__).parent / "fixtures"

REQUIREMENT_URL = re.compile(r"api\.neso\.energy/.*3635fd80")
UTILISATION_URL = re.compile(r"api\.neso\.energy/.*3ebf77d7")

#: The unit catalogue is the only DISTINCT query, so it is matched on that.
UNITS_URL = re.compile(r"api\.neso\.energy/.*DISTINCT")

#: The DNO licence-area package and the newest GeoJSON file it lists.
DNO_PACKAGE_URL = (
    "https://api.neso.energy/api/3/action/package_show"
    "?id=gis-boundaries-for-gb-dno-license-areas"
)
DNO_BOUNDARIES_URL = "https://api.neso.energy/dataset/new-boundaries.geojson"
DNO_OLDER_BOUNDARIES_URL = "https://api.neso.energy/dataset/old-boundaries.geojson"

#: NESO's "DFS 12 Zones GeoJson Map" download.
DFS_ZONES_URL = "https://www.neso.energy/document/376656/download"

#: Mid-morning on an event day, before the 12:00 bid deadline is published.
EVENT_DAY = "2026-12-08 10:00:00+00:00"


def load_response(name: str) -> dict[str, Any]:
    """Return a saved NESO API response."""
    return json.loads((FIXTURE_DIRECTORY / name).read_text())


def utilisation_records(name: str = "utilisation_2026-12-08.json") -> list[dict[str, Any]]:
    """Return the records of a saved utilisation response."""
    return load_response(name)["result"]["records"]


def requirement_records(
    name: str = "requirement_2026-12-08.json",
) -> list[dict[str, Any]]:
    """Return the records of a saved service requirement response."""
    return load_response(name)["result"]["records"]


def response_of(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Return ``records`` wrapped in the API's envelope."""
    return {"success": True, "result": {"records": records}}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: Any) -> None:
    """Let Home Assistant load the integration from custom_components."""
    return None


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Return a config entry for the Hildebrand zone 10 unit."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=f"NESO DFS {DEFAULT_UNIT_ID}",
        unique_id=DEFAULT_UNIT_ID,
        data={
            CONF_UNIT_ID: DEFAULT_UNIT_ID,
            CONF_PARTICIPANT_NAME: DEFAULT_PARTICIPANT_NAME,
            CONF_ZONE: 10,
            CONF_COMPARISON_UNIT_ID: DEFAULT_COMPARISON_UNIT_ID,
        },
    )


@pytest.fixture
def neso_api(aioclient_mock: Any) -> Any:
    """Serve the saved event-day responses for both NESO resources."""
    aioclient_mock.get(UNITS_URL, json=load_response("units.json"))
    aioclient_mock.get(REQUIREMENT_URL, json=load_response("requirement_2026-12-08.json"))
    aioclient_mock.get(UTILISATION_URL, json=load_response("utilisation_2026-12-08.json"))
    return aioclient_mock


@pytest.fixture
def dno_api(aioclient_mock: Any) -> Any:
    """Serve the DNO licence-area package and its newest GeoJSON file."""
    aioclient_mock.get(DNO_PACKAGE_URL, json=load_response("dno_package.json"))
    aioclient_mock.get(DNO_BOUNDARIES_URL, json=load_response("dno_boundaries.json"))
    return aioclient_mock


def zones_download() -> bytes:
    """Return the DFS zones as the zip NESO serves."""
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(
            "12_Zones_DFS.geojson", (FIXTURE_DIRECTORY / "dfs_zones.geojson").read_text()
        )
    return archive.getvalue()


@pytest.fixture
def zones_api(aioclient_mock: Any) -> Any:
    """Serve NESO's zipped DFS zone polygons."""
    aioclient_mock.get(DFS_ZONES_URL, content=zones_download())
    return aioclient_mock


@pytest.fixture
def new_window_events(hass: HomeAssistant) -> list[Event]:
    """Collect every new-window event fired during a test, in order.

    The listener is a callback so the bus runs it inline; a plain function
    would be handed to the executor, which does not preserve order.
    """
    collected: list[Event] = []

    @callback
    def collect(event: Event) -> None:
        collected.append(event)

    hass.bus.async_listen(EVENT_NEW_WINDOW, collect)
    return collected
