"""Poll NESO on the bid-publication schedule and keep the windows up to date."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .alerter import WindowAlerter
from .api import NesoApiError, NesoDataPortalClient
from .const import (
    CONF_COMPARISON_UNIT_ID,
    CONF_HISTORY_DAYS,
    CONF_PARTICIPANT_NAME,
    CONF_UNIT_ID,
    CONF_ZONE,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_PARTICIPANT_NAME,
    DOMAIN,
    REQUIREMENT_TYPE_LIVE,
)
from .model import DfsWindow, NesoDataError, ServiceRequirement
from .parsing import (
    GRID_ZONE,
    parse_half_hour,
    parse_records,
    parse_service_requirement,
    zone_of_unit,
)
from .windows import build_windows

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class NesoDfsData:
    """What the integration knows after a poll."""

    windows: tuple[DfsWindow, ...] = ()
    requirements: tuple[ServiceRequirement, ...] = ()
    polled_utilisation: bool = False
    last_polled: datetime | None = None

    def next_window(self, moment: datetime) -> DfsWindow | None:
        """Return the window in progress, or the next one to start."""
        return next(
            (window for window in self.windows if window.end > moment),
            None,
        )

    def active_window(self, moment: datetime) -> DfsWindow | None:
        """Return the window ``moment`` falls inside, if any."""
        return next(
            (window for window in self.windows if window.contains(moment)),
            None,
        )

    def next_bid_deadline(self, moment: datetime) -> datetime | None:
        """Return the earliest bid deadline still ahead of ``moment``."""
        deadlines = sorted(
            requirement.bid_deadline
            for requirement in self.requirements
            if requirement.bid_deadline is not None and requirement.bid_deadline > moment
        )
        return deadlines[0] if deadlines else None


class NesoDfsCoordinator(DataUpdateCoordinator[NesoDfsData]):
    """Fetch accepted DFS bids for one unit and alert on new windows.

    The coordinator has no fixed interval: ``__init__`` of the integration
    drives it from a time-pattern listener, because NESO only publishes
    accepted bids in a narrow window around the daily bid deadlines.
    """

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: NesoDataPortalClient,
        alerter: WindowAlerter,
    ) -> None:
        """Store the collaborators and read the unit configuration."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} {entry.data[CONF_UNIT_ID]}",
            update_interval=None,
            config_entry=entry,
        )
        self._client = client
        self._alerter = alerter
        self.unit_id: str = entry.data[CONF_UNIT_ID]
        self.comparison_unit_id: str | None = (
            entry.options.get(CONF_COMPARISON_UNIT_ID, entry.data.get(CONF_COMPARISON_UNIT_ID))
            or None
        )
        self.participant_name: str = (
            entry.options.get(CONF_PARTICIPANT_NAME)
            or entry.data.get(CONF_PARTICIPANT_NAME)
            or DEFAULT_PARTICIPANT_NAME
        )
        self.zone: int = entry.data.get(CONF_ZONE) or zone_of_unit(self.unit_id)
        self.history_days: int = int(
            entry.options.get(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS) or 0
        )

    async def _async_update_data(self) -> NesoDfsData:
        """Check for a requirement, then read accepted bids if there is one."""
        _LOGGER.debug(
            "Polling NESO DFS for unit %s (zone %s, comparison %s)",
            self.unit_id,
            self.zone,
            self.comparison_unit_id or "none",
        )
        today = datetime.now(GRID_ZONE).date()
        since = today - timedelta(days=self.history_days)
        known = self.data or NesoDfsData()

        try:
            requirements = self._relevant_requirements(
                parse_records(
                    await self._client.async_fetch_service_requirements(today),
                    parse_service_requirement,
                    "service requirement",
                ),
                today,
            )
        except (NesoApiError, NesoDataError) as error:
            _LOGGER.warning("Could not read NESO service requirements: %s", error)
            raise UpdateFailed(str(error)) from error

        if not requirements and not self.history_days:
            _LOGGER.debug(
                "No live zone %s requirement open to %s; skipping the utilisation query",
                self.zone,
                self.participant_name,
            )
            return NesoDfsData(
                windows=tuple(
                    window for window in known.windows if window.delivery_date >= since
                ),
                requirements=(),
                polled_utilisation=False,
                last_polled=datetime.now(GRID_ZONE),
            )

        unit_ids = [self.unit_id]
        if self.comparison_unit_id:
            unit_ids.append(self.comparison_unit_id)

        try:
            half_hours = [
                half_hour
                for half_hour in parse_records(
                    await self._client.async_fetch_utilisation(unit_ids, since),
                    parse_half_hour,
                    "utilisation report",
                )
                if half_hour.delivery_date >= since
            ]
        except (NesoApiError, NesoDataError) as error:
            _LOGGER.warning("Could not read the NESO utilisation report: %s", error)
            raise UpdateFailed(str(error)) from error

        windows = build_windows(half_hours, self.unit_id, self.comparison_unit_id)
        _LOGGER.debug(
            "Read %d half-hours for unit %s; %d session(s) built",
            len(half_hours),
            self.unit_id,
            len(windows),
        )
        # Backfilled sessions are history, not news, so they raise no alert.
        await self._alerter.async_announce(
            [window for window in windows if window.delivery_date >= today]
        )

        return NesoDfsData(
            windows=tuple(windows),
            requirements=tuple(requirements),
            polled_utilisation=True,
            last_polled=datetime.now(GRID_ZONE),
        )

    def _relevant_requirements(
        self, requirements: list[ServiceRequirement], today: date
    ) -> list[ServiceRequirement]:
        """Return live requirements that offer this unit's zone to its participant.

        Delivery dates are filtered here as well as in the query, because the
        client drops its date filter if the endpoint rejects the comparison.
        """
        return [
            requirement
            for requirement in requirements
            if requirement.delivery_date >= today
            and requirement.service_requirement_type.casefold()
            == REQUIREMENT_TYPE_LIVE.casefold()
            and requirement.cap_for_zone(self.zone) > 0
            and requirement.allows_participant(self.participant_name)
        ]
