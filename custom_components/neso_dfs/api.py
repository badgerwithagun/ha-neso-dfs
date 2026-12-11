"""Read the NESO data portal over its public CKAN SQL endpoint.

No API key is needed. The endpoint is documented at
https://www.neso.energy/data-portal/demand-flexibility.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import date
from typing import Any
from urllib.parse import quote

from aiohttp import ClientError, ClientSession, ClientTimeout

from .const import REQUIREMENT_TYPE_LIVE, STATUS_ACCEPTED

_LOGGER = logging.getLogger(__name__)

API_URL = "https://api.neso.energy/api/3/action/datastore_search_sql"

#: Current DFS Utilisation Report, holding one row per unit per half-hour bid.
RESOURCE_UTILISATION_REPORT = "3ebf77d7-05df-466e-a023-dc45a90efeea"

#: DFS Service Requirement, holding the bid deadline and zonal caps per event.
RESOURCE_SERVICE_REQUIREMENT = "3635fd80-49d7-4d02-964d-cc8c08d50302"

REQUEST_TIMEOUT_SECONDS = 30
ROW_LIMIT = 5000

#: Statuses that mean the endpoint rejected the query itself rather than failing.
_QUERY_REJECTED_STATUSES = frozenset({400, 409, 422})


class NesoApiError(Exception):
    """Raised when the NESO data portal cannot be read."""


class NesoQueryError(NesoApiError):
    """Raised when the NESO data portal rejects a query."""


def quote_literal(value: str) -> str:
    """Return ``value`` as a single-quoted SQL literal."""
    return "'" + value.replace("'", "''") + "'"


class NesoDataPortalClient:
    """Minimal read-only client for the datastore SQL action."""

    def __init__(self, session: ClientSession) -> None:
        """Store the shared HTTP session."""
        self._session = session
        self._supports_date_filter = True

    @property
    def supports_date_filter(self) -> bool:
        """Return whether the endpoint accepts a ``Delivery Date`` comparison.

        The column's type is not documented, so the first rejection turns the
        filter off for the rest of the session and rows are filtered in code.
        """
        return self._supports_date_filter

    async def async_fetch_units(self) -> list[dict[str, Any]]:
        """Return every distinct participant, unit and zone NESO has published.

        Used at setup to offer the zones and providers that actually exist,
        rather than asking for a unit id to be typed from memory.
        """
        return await self._async_request(
            f'SELECT DISTINCT "Registered DFS Participant", "DFS Unit ID", "Zone" '
            f'FROM "{RESOURCE_UTILISATION_REPORT}" '
            f'ORDER BY "DFS Unit ID" ASC LIMIT {ROW_LIMIT}'
        )

    async def async_fetch_service_requirements(self, from_date: date) -> list[dict[str, Any]]:
        """Return service requirement rows for ``from_date`` onwards."""
        return await self._async_fetch(
            RESOURCE_SERVICE_REQUIREMENT, conditions=[], from_date=from_date
        )

    async def async_fetch_utilisation(
        self, unit_ids: Sequence[str], from_date: date
    ) -> list[dict[str, Any]]:
        """Return utilisation report rows for ``unit_ids`` from ``from_date``."""
        if not unit_ids:
            return []
        units = ", ".join(quote_literal(unit_id) for unit_id in unit_ids)
        return await self._async_fetch(
            RESOURCE_UTILISATION_REPORT,
            conditions=[
                f'"DFS Unit ID" IN ({units})',
                f'"Status" = {quote_literal(STATUS_ACCEPTED)}',
                f'"Service Requirement Type" = {quote_literal(REQUIREMENT_TYPE_LIVE)}',
            ],
            from_date=from_date,
        )

    async def _async_fetch(
        self, resource_id: str, conditions: Sequence[str], from_date: date
    ) -> list[dict[str, Any]]:
        """Run a query, dropping the date filter if the endpoint rejects it."""
        if self._supports_date_filter:
            dated = [*conditions, f'"Delivery Date" >= {quote_literal(from_date.isoformat())}']
            try:
                return await self._async_request(_build_sql(resource_id, dated))
            except NesoQueryError:
                _LOGGER.warning(
                    "NESO rejected a 'Delivery Date' comparison; "
                    "falling back to filtering delivery dates in code"
                )
                self._supports_date_filter = False

        return await self._async_request(_build_sql(resource_id, conditions))

    async def _async_request(self, sql: str) -> list[dict[str, Any]]:
        """Run one SQL query, retrying once after a network error."""
        url = f"{API_URL}?sql={quote(sql)}"
        _LOGGER.debug("Querying NESO: %s", sql)

        try:
            return await self._async_attempt(url)
        except NesoQueryError:
            raise
        except (ClientError, TimeoutError) as error:
            _LOGGER.debug("NESO API request failed (%s); retrying once", error)

        try:
            return await self._async_attempt(url)
        except (ClientError, TimeoutError) as error:
            raise NesoApiError(f"NESO API request failed: {error}") from error

    async def _async_attempt(self, url: str) -> list[dict[str, Any]]:
        """Perform a single HTTP request and return its records."""
        async with self._session.get(
            url, timeout=ClientTimeout(total=REQUEST_TIMEOUT_SECONDS)
        ) as response:
            body = await response.text()
            if response.status in _QUERY_REJECTED_STATUSES:
                raise NesoQueryError(
                    f"NESO rejected the query with HTTP {response.status}: {body[:500]}"
                )
            if response.status != 200:
                raise NesoApiError(f"NESO API returned HTTP {response.status}: {body[:500]}")
            payload = await response.json(content_type=None)

        if not isinstance(payload, dict) or not payload.get("success"):
            raise NesoQueryError(f"NESO API reported failure: {str(payload)[:500]}")

        result = payload.get("result")
        if not isinstance(result, dict) or "records" not in result:
            raise NesoApiError(f"NESO API response has no records: {str(payload)[:500]}")

        records = result["records"]
        if not isinstance(records, list):
            raise NesoApiError("NESO API returned records in an unexpected shape")
        return records


def _build_sql(resource_id: str, conditions: Sequence[str]) -> str:
    """Return a SELECT over ``resource_id`` with the newest rows first."""
    where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    return f'SELECT * FROM "{resource_id}"{where} ORDER BY "_id" DESC LIMIT {ROW_LIMIT}'
