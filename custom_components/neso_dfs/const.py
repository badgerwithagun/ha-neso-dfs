"""Constants for the NESO Demand Flexibility Service integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "neso_dfs"

CONF_UNIT_ID: Final = "unit_id"
CONF_ZONE: Final = "zone"
CONF_PARTICIPANT_NAME: Final = "participant_name"
CONF_COMPARISON_UNIT_ID: Final = "comparison_unit_id"
CONF_HISTORY_DAYS: Final = "history_days"

#: The action that resolves a postcode or a position to its DNO licence area.
SERVICE_LOOKUP_DNO: Final = "lookup_dno"
ATTR_POSTCODE: Final = "postcode"

DEFAULT_UNIT_ID: Final = "HILD-10-Z10"
DEFAULT_PARTICIPANT_NAME: Final = "HILDEBRAND TECHNOLOGY LIMITED"
DEFAULT_COMPARISON_UNIT_ID: Final = "OCTO-10-Z10"

#: Days of past sessions to keep in the calendar. Zero means today onwards only.
DEFAULT_HISTORY_DAYS: Final = 0

#: Upper bound on the history option.
MAXIMUM_HISTORY_DAYS: Final = 365

EVENT_NEW_WINDOW: Final = f"{DOMAIN}_new_window"

STORAGE_VERSION: Final = 2
STORAGE_KEY_TEMPLATE: Final = f"{DOMAIN}.alerted_windows.{{entry_id}}"

#: Timezone the NESO ``*_Local`` columns and the poll schedule are expressed in.
GRID_TIME_ZONE: Final = "Europe/London"

#: Local clock times at which the coordinator refreshes. NESO publishes accepted
#: bids roughly an hour after a bid deadline, and deadlines observed so far fall
#: between 10:00 and 13:00, so polling 10:00-14:00 covers publication with a
#: half-hour of slack either side.
POLL_TIMES: Final[tuple[tuple[int, int], ...]] = (
    (10, 0),
    (10, 30),
    (11, 0),
    (11, 30),
    (12, 0),
    (12, 30),
    (13, 0),
    (13, 30),
    (14, 0),
)

#: Entries are dropped from the alert state this long after a window has ended.
ALERT_STATE_RETENTION_DAYS: Final = 14

DIRECTION_DOWNWARDS: Final = "Downwards"
DIRECTION_UPWARDS: Final = "Upwards"

STATUS_ACCEPTED: Final = "Accepted"
REQUIREMENT_TYPE_LIVE: Final = "Live"
