"""Print the DFS windows NESO has published for a unit, from the live API.

The unit tests never call NESO. This script is the one manual check against the
real endpoint::

    .venv/bin/python scripts/live_check.py --unit HILD-10-Z10 --days 7
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from custom_components.neso_dfs.api import (
    NesoApiError,
    NesoDataPortalClient,
)
from custom_components.neso_dfs.parsing import (
    parse_half_hour,
    parse_records,
    parse_service_requirement,
)
from custom_components.neso_dfs.summary import summarise_window
from custom_components.neso_dfs.windows import build_windows


async def report(unit_id: str, comparison_unit_id: str | None, days: int) -> int:
    """Print requirements and windows for the last ``days`` days."""
    since = date.today() - timedelta(days=days)

    # trust_env lets the session honour HTTPS_PROXY when one is set; Home
    # Assistant's own session does not need it.
    async with aiohttp.ClientSession(trust_env=True) as session:
        client = NesoDataPortalClient(session)
        try:
            requirements = parse_records(
                await client.async_fetch_service_requirements(since),
                parse_service_requirement,
                "service requirement",
            )
            unit_ids = [unit_id] + ([comparison_unit_id] if comparison_unit_id else [])
            half_hours = parse_records(
                await client.async_fetch_utilisation(unit_ids, since),
                parse_half_hour,
                "utilisation report",
            )
        except NesoApiError as error:
            print(f"NESO could not be read: {error}")
            return 1

    print(f"Requirements since {since}: {len(requirements)}")
    for requirement in sorted(requirements, key=lambda item: item.delivery_date)[-5:]:
        print(
            f"  {requirement.delivery_date} event {requirement.event_id} "
            f"{requirement.service_requirement_type} "
            f"{requirement.start:%H:%M}-{requirement.end:%H:%M} "
            f"deadline {requirement.bid_deadline} "
            f"caps {requirement.zonal_caps}"
        )

    windows = build_windows(half_hours, unit_id, comparison_unit_id)
    print(f"\nHalf-hours for {unit_ids}: {len(half_hours)}")
    print(f"Windows for {unit_id}: {len(windows)}")
    for window in windows:
        print(f"  {summarise_window(window)}")
        if window.comparison_unit_id:
            print(
                f"    {window.comparison_unit_id}: "
                f"{window.comparison_minimum_price_pence_per_kwh:.1f}-"
                f"{window.comparison_maximum_price_pence_per_kwh:.1f}p/kWh"
            )

    return 0 if windows else 1


def main() -> int:
    """Parse arguments and run the report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unit", default="HILD-10-Z10")
    parser.add_argument("--comparison-unit", default="OCTO-10-Z10")
    parser.add_argument("--days", type=int, default=7)
    arguments = parser.parse_args()
    return asyncio.run(
        report(arguments.unit, arguments.comparison_unit or None, arguments.days)
    )


if __name__ == "__main__":
    raise SystemExit(main())
