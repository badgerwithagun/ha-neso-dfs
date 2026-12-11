"""Render a DFS window as the one line an alert needs to carry."""

from __future__ import annotations

from .const import DIRECTION_DOWNWARDS, DIRECTION_UPWARDS
from .model import DfsWindow
from .parsing import zone_of_unit

_DIRECTION_WORDS = {
    DIRECTION_DOWNWARDS.casefold(): "reduce",
    DIRECTION_UPWARDS.casefold(): "increase",
}


def direction_word(direction: str) -> str:
    """Return the household-facing word for a NESO event type."""
    return _DIRECTION_WORDS.get(direction.casefold(), direction.casefold())


def format_price_range(minimum: float, maximum: float) -> str:
    """Return a price range in pence per kWh, collapsing equal bounds."""
    low, high = f"{minimum:.1f}", f"{maximum:.1f}"
    return f"{low}p/kWh" if low == high else f"{low}–{high}p/kWh"


def summarise_window(window: DfsWindow, *, is_update: bool = False) -> str:
    """Return the alert text for ``window``."""
    day = f"{window.start:%a} {window.start.day} {window.start:%b}"
    times = f"{window.start:%H:%M}–{window.end:%H:%M}"
    prices = format_price_range(
        window.minimum_price_pence_per_kwh, window.maximum_price_pence_per_kwh
    )
    extended = " extended" if is_update else ""
    return (
        f"DFS {direction_word(window.direction)} session{extended} "
        f"(zone {zone_of_unit(window.unit_id)}) {day} {times}, {prices}. "
        "Check the Uswitch app to join."
    )
