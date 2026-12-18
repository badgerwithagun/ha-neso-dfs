# NESO Demand Flexibility Service for Home Assistant

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=badgerwithagun&repository=ha-neso-dfs&category=integration)
[![hacs](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)
[![licence](https://img.shields.io/github/license/badgerwithagun/ha-neso-dfs.svg)](LICENSE)

Alerts you when NESO accepts a Demand Flexibility Service (DFS) bid from the
provider behind your flexibility scheme, so you can join the session by hand and
plan household load around it.

It was built for [Uswitch Reduce & Earn](https://www.uswitch.com/mobile-app/power-hours/reduce-and-earn/),
which bids into DFS through Hildebrand Technology Ltd, but it works for any
registered DFS participant and any of NESO's twelve zones.

## What it does

Every poll reads NESO's public data portal and turns newly accepted half-hourly
bids into sessions:

| Entity | What it tells you |
| --- | --- |
| `calendar.<name>_sessions` | Sessions as calendar events, each carrying its expected rate of return. Put it on a dashboard to see the week at a glance. Past sessions appear once the history option is set. |
| `sensor.<name>_next_session` | When the next session starts. Attributes carry its end, direction, price range, duration, event ID and the next bid deadline. |
| `binary_sensor.<name>_session_in_progress` | On for the duration of a session. |
| `sensor.<name>_current_session_rate` | What you are earning right now, in p/kWh. A session's price changes every half-hour, so this is neither its minimum nor its maximum. Unknown when no session is running. |

Plus a **`neso_dfs_new_window` event**, fired once per new session and once more
if a later poll extends one. Turn it into a phone notification with an
automation.

`<name>` is the device name, for example
`sensor.neso_dfs_hild_10_z10_next_session`.

The integration does **not** join sessions. Uswitch has no public API for that,
and opting in is manual by design.

### An accepted bid is a strong signal, not a confirmation

The provider may bid on behalf of other brands, and your scheme may offer a
shorter window than the bid covers. Uswitch's own announcement sometimes lands
before the poll picks the bid up, so treat the alert as a backstop as much as an
early warning.

## Installation

Requires Home Assistant 2025.3 or later.

### HACS

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=badgerwithagun&repository=ha-neso-dfs&category=integration)

That button opens this repository in HACS on your own Home Assistant. Install
**NESO Demand Flexibility Service**, restart Home Assistant, then add the
integration:

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=neso_dfs)

Without the buttons: HACS → three-dot menu → **Custom repositories** → add
`https://github.com/badgerwithagun/ha-neso-dfs` with category **Integration**;
then **Settings → Devices & services → Add integration → NESO Demand Flexibility
Service**.

### Manually

Copy `custom_components/neso_dfs` into your Home Assistant `config/custom_components`
directory and restart.

## Configuration

Setup asks one question, from a dropdown built out of NESO's own published
data: **Provider to watch**. The list shows only the providers that actually
bid in your zone, each with its unit ID — `HILDEBRAND TECHNOLOGY LIMITED
(HILD-10-Z10)` for Uswitch Reduce & Earn. You can also pick a second provider
whose accepted price is reported alongside for context.

The zone is not asked for. It is the zone covering Home Assistant's home
location (**Settings → System → Home location**), worked out from NESO's
[`12_Zones_DFS.geojson`](https://www.neso.energy/data-portal/demand-flexibility)
polygons, and the provider step says so: "These providers bid into your home;
zone 10…". When the home location falls in none of the zones, setup
asks for the postcode of the home instead and resolves that to its zone.

The comparison provider can be changed later under the integration's
**Configure**, along with **Keep past sessions for**: the number of days of
already-delivered sessions to fetch and show in the calendar. It defaults to
zero, which keeps today onwards only. Backfilled sessions raise no alert. To
watch a second provider or zone, add another entry.

Note that a unit ID cannot be guessed: the middle number is the provider's own
index, not the zone. Zone 10 holds `HILD-10-Z10` but also `AXLE-01-Z10` and
`INFI-14-Z10`, which is why the list is read from NESO rather than constructed.

## Which distribution network operator?

The `neso_dfs.lookup_dno` action resolves Home Assistant's home location — the
latitude and longitude set under **Settings → System → Home location** — to
the distribution network operator that covers it: the two-digit MPAN
distributor id, its GSP group, the operator and the licence area.

```yaml
action: neso_dfs.lookup_dno
```

It takes no arguments and answers as a response (`return_response: true`, or
the response view in Developer tools → Actions):

```yaml
dno_id: 12
gsp_group: _C
operator: UKPN
operator_name: UK Power Networks
area: London
postcode: E1 6AN
```

The home location is resolved to its nearest postcode through
[postcodes.io](https://postcodes.io), whose eastings and northings are on the
same Ordnance Survey grid as NESO's fourteen licence-area polygons, so the
point drops straight into the polygon test and nothing needs a projection.
Both sources are public and need no key. The home location is only as exact as
that postcode's centroid.

Northern Ireland has its own network (NIE Networks) and no GB DNO, so its
postcodes are reported rather than guessed at. On an independent network an
MPAN carries the IDNO's own distributor id; the lookup reports the regional DNO
whose licence area the property sits in. Note too that the DNO is not the DFS
zone: the twelve zones follow transmission constraints and cut across the
licence areas, so setup takes the zone from the twelve-zone file, never from
these licence areas.

## Logging

Everything is logged under `custom_components.neso_dfs`: entry setup, unload
and removal, option changes, the config-flow zone detection and postcode
fallback, every poll, NESO API failures and each new session. To see debug
detail in your log, add this to `configuration.yaml` and restart:

```yaml
logger:
  logs:
    custom_components.neso_dfs: debug
```

## Alerting

The integration fires an event rather than sending a notification, so you choose
the channel. Add an automation like this:

```yaml
automation:
  - alias: NESO DFS session alert
    triggers:
      - trigger: event
        event_type: neso_dfs_new_window
    actions:
      - action: notify.mobile_app_your_phone
        data:
          title: >-
            {{ 'DFS session extended' if trigger.event.data.is_update
               else 'DFS session accepted' }}
          message: "{{ trigger.event.data.summary }}"
```

`trigger.event.data.summary` reads, for example:

> DFS reduce session (zone 10) Tue 8 Dec 16:00–23:00, 16.1–26.1p/kWh. Check the
> Uswitch app to join.

The full event payload:

| Field | Example |
| --- | --- |
| `unit_id` | `HILD-10-Z10` |
| `delivery_date` | `2026-12-08` |
| `event_id` | `248` |
| `direction` | `Downwards` (reduce) or `Upwards` (increase) |
| `start`, `end` | ISO timestamps |
| `duration_minutes` | `420` |
| `minimum_price_pence_per_kwh`, `maximum_price_pence_per_kwh` | `16.081`, `26.07` |
| `comparison_unit_id` and its price range | `OCTO-10-Z10`, `40.0`, `40.0` |
| `is_update` | `true` when a known window was extended |
| `summary` | the sentence above |

## How it polls

NESO publishes accepted bids about an hour after a bid deadline, and deadlines
observed so far fall between 10:00 and 13:00 UK time. The integration therefore
refreshes every half hour from 10:00 to 14:00 UK time — nine polls a day,
regardless of your Home Assistant time zone — plus once at startup.

Each poll first reads the **DFS Service Requirement** resource. It queries the
utilisation report only when a live requirement for today or later offers a
non-zero cap in your zone to your participant, so quiet days cost one request.

Alerted windows are remembered in Home Assistant's storage, so a restart does
not re-alert. A failed or empty fetch never alerts.

The first poll after you add the integration has nothing remembered yet, so
expect one alert per session already published for today. That burst happens
once.

Sessions are built from NESO's local-time columns. On the autumn clock change a
local time such as `01:00` happens twice and the earlier occurrence is taken.
DFS sessions run in the evening peak, so this has yet to shift a session.

## Data source

NESO's public CKAN SQL endpoint, no key needed:

- `https://api.neso.energy/api/3/action/datastore_search_sql`
- DFS Utilisation Report: `3ebf77d7-05df-466e-a023-dc45a90efeea`
- DFS Service Requirement: `3635fd80-49d7-4d02-964d-cc8c08d50302`
- [GB DNO Licence Areas](https://www.neso.energy/data-portal/gis-boundaries-for-gb-dno-license-areas) package, for the `lookup_dno` action
- `https://api.postcodes.io` for postcode coordinates, and
  [postcodes.io](https://postcodes.io) for postcodes

See the [dataset page](https://www.neso.energy/data-portal/demand-flexibility).
Resource IDs and column names change between NESO data years; the integration
reports a column it cannot read rather than alerting on nothing.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
```

```bash
.venv/bin/python -m pytest
```

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

Tests run entirely on saved API responses in `tests/fixtures`, captured from the
live endpoint; nothing in the suite calls NESO. For a manual check against the
real API:

```bash
.venv/bin/python scripts/live_check.py --unit HILD-10-Z10 --days 7
```

Brand images live in `custom_components/neso_dfs/brand`, where HACS looks for
them. The same files are what you would submit to
[home-assistant/brands](https://github.com/home-assistant/brands), which is where
Home Assistant serves integration icons from once an integration is listed there.

## Related integrations

- [ha-nationalgrid](https://github.com/KeithB/ha-nationalgrid) — a national DFS
  Inactive / Scheduled / Active sensor, with no provider or zone filter.
- [Hildebrand Glow (DCC)](https://github.com/HandyHat/ha-hildebrandglow-dcc) —
  smart-meter consumption, useful for checking how much you actually cut.

## Licence

MIT. Not affiliated with NESO, Uswitch or Hildebrand Technology.
