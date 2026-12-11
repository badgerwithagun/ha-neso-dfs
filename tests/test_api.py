"""Reading the NESO data portal over its public SQL endpoint."""

from __future__ import annotations

import re
from datetime import date

import pytest
from aiohttp import ClientError
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMockResponse,
)

from custom_components.neso_dfs.api import (
    NesoApiError,
    NesoDataPortalClient,
    NesoQueryError,
    quote_literal,
)

from .conftest import UTILISATION_URL, load_response, response_of

TODAY = date(2026, 12, 8)
DATED_QUERY = re.compile(r"Delivery%20Date%22%20%3E%3D")


def client_for(hass: HomeAssistant) -> NesoDataPortalClient:
    """Return a client on Home Assistant's shared session."""
    return NesoDataPortalClient(async_get_clientsession(hass))


async def test_the_utilisation_query_narrows_to_this_unit_and_accepted_live_bids(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(UTILISATION_URL, json=load_response("utilisation_2026-12-08.json"))

    records = await client_for(hass).async_fetch_utilisation(["HILD-10-Z10"], TODAY)

    assert len(records) == 19
    requested = str(aioclient_mock.mock_calls[0][1])
    assert "HILD-10-Z10" in requested
    assert "Accepted" in requested
    assert "Live" in requested
    assert "2026-12-08" in requested


async def test_no_request_is_made_without_a_unit(hass: HomeAssistant, aioclient_mock) -> None:
    assert await client_for(hass).async_fetch_utilisation([], TODAY) == []
    assert aioclient_mock.call_count == 0


async def test_a_rejected_date_comparison_falls_back_to_filtering_in_code(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(DATED_QUERY, status=409, json={"success": False})
    aioclient_mock.get(UTILISATION_URL, json=response_of([{"_id": 1}]))
    client = client_for(hass)

    records = await client.async_fetch_utilisation(["HILD-10-Z10"], TODAY)

    assert records == [{"_id": 1}]
    assert not client.supports_date_filter
    assert aioclient_mock.call_count == 2


async def test_the_date_comparison_is_dropped_for_later_queries_too(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(DATED_QUERY, status=409, json={"success": False})
    aioclient_mock.get(UTILISATION_URL, json=response_of([]))
    client = client_for(hass)
    await client.async_fetch_utilisation(["HILD-10-Z10"], TODAY)

    await client.async_fetch_utilisation(["HILD-10-Z10"], TODAY)

    assert aioclient_mock.call_count == 3


async def test_a_network_error_is_retried_once_then_reported(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(UTILISATION_URL, exc=ClientError("connection reset"))

    with pytest.raises(NesoApiError, match="connection reset"):
        await client_for(hass).async_fetch_utilisation(["HILD-10-Z10"], TODAY)

    assert aioclient_mock.call_count == 2


async def test_a_server_error_is_reported_without_retrying(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(UTILISATION_URL, status=503, text="upstream unavailable")

    with pytest.raises(NesoApiError, match="503"):
        await client_for(hass).async_fetch_utilisation(["HILD-10-Z10"], TODAY)


async def test_a_failure_reported_in_the_envelope_is_a_query_error(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(UTILISATION_URL, json={"success": False, "error": "bad column"})

    with pytest.raises(NesoQueryError, match="bad column"):
        await client_for(hass).async_fetch_utilisation(["HILD-10-Z10"], TODAY)


async def test_a_response_without_records_is_reported(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(UTILISATION_URL, json={"success": True, "result": {}})

    with pytest.raises(NesoApiError, match="no records"):
        await client_for(hass).async_fetch_utilisation(["HILD-10-Z10"], TODAY)


def test_a_quote_in_a_unit_id_cannot_break_out_of_its_literal() -> None:
    assert quote_literal("O'BRIEN-1-Z1") == "'O''BRIEN-1-Z1'"


async def test_records_in_an_unexpected_shape_are_reported(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(UTILISATION_URL, json={"success": True, "result": {"records": "none"}})

    with pytest.raises(NesoApiError, match="unexpected shape"):
        await client_for(hass).async_fetch_utilisation(["HILD-10-Z10"], TODAY)


async def test_a_single_network_blip_is_survived(hass: HomeAssistant, aioclient_mock) -> None:
    attempts: list[int] = []

    async def respond(method, url, data):
        attempts.append(1)
        if len(attempts) == 1:
            raise ClientError("connection reset")
        return AiohttpClientMockResponse(method, url, json=response_of([{"_id": 1}]))

    aioclient_mock.get(UTILISATION_URL, side_effect=respond)

    assert await client_for(hass).async_fetch_utilisation(["HILD-10-Z10"], TODAY) == [
        {"_id": 1}
    ]
