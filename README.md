# NESO Demand Flexibility Service for Home Assistant

Alerts you when NESO accepts a Demand Flexibility Service (DFS) bid from the
provider behind your flexibility scheme, so you can join the session by hand and
plan household load around it.

It was built for [Uswitch Reduce & Earn](https://www.uswitch.com/mobile-app/power-hours/reduce-and-earn/),
which bids into DFS through Hildebrand Technology Ltd, but it works for any
registered DFS participant and any of NESO's twelve zones.

## What it does

Every poll reads NESO's public data portal and turns newly accepted half-hourly
bids into windows:

- **`sensor.<name>_next_dfs_window`** — the start of the window in progress or
  the next to come, with end, direction, price range and event ID as attributes.
- **`binary_sensor.<name>_dfs_window_active`** — on for the duration of a window.
- **`neso_dfs_new_window` event** — fired once per new window, and once more if a
  later poll extends one. Turn this into a phone notification with an automation.

The integration does **not** join sessions. Uswitch has no public API for that,
and opting in is manual by design.

### An accepted bid is a strong signal, not a confirmation

The provider may bid on behalf of other brands, and your scheme may offer a
shorter window than the bid covers. Uswitch's own announcement sometimes lands
before the poll picks the bid up, so treat the alert as a backstop as much as an
early warning.

## Installation

### HACS

1. HACS → three-dot menu → **Custom repositories**.
2. Add `https://github.com/badgerwithagun/ha-neso-dfs` with category
   **Integration**.
3. Install **NESO Demand Flexibility Service**, then restart Home Assistant.
4. **Settings → Devices & services → Add integration → NESO Demand Flexibility
   Service**.

### Manually

Copy `custom_components/neso_dfs` into your Home Assistant `config/custom_components`
directory and restart.

## Configuration

| Option | Default | What it is |
| --- | --- | --- |
| DFS unit ID | `HILD-10-Z10` | The unit to watch, `<PREFIX>-<NN>-Z<zone>`. The number after `Z` is the DFS zone. |
| Registered DFS participant | `HILDEBRAND TECHNOLOGY LIMITED` | Checked against a requirement's eligible participants before the utilisation report is queried. |
| Comparison unit ID | `OCTO-10-Z10` | Reported alongside for context. Leave empty to skip. |

The participant and comparison unit can be changed later under the integration's
**Configure**. Everything but the unit ID is editable; add a second entry to
watch another unit.

### Finding your zone and unit

NESO procures DFS across twelve zones. Find yours in NESO's
[`12_Zones_DFS.geojson`](https://www.neso.energy/data-portal/demand-flexibility)
(the `Region` property), then look up your provider's unit in the
[registered providers list](https://www.neso.energy/industry-information/balancing-services/demand-flexibility-service/approved-providers-list).
Each provider has one unit per zone. Somerset, for example, is zone 10, so
Hildebrand's unit there is `HILD-10-Z10`.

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

## Data source

NESO's public CKAN SQL endpoint, no key needed:

- `https://api.neso.energy/api/3/action/datastore_search_sql`
- DFS Utilisation Report: `3ebf77d7-05df-466e-a023-dc45a90efeea`
- DFS Service Requirement: `3635fd80-49d7-4d02-964d-cc8c08d50302`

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
