# Radio Thermostat (Extended) — Home Assistant custom component

An extended version of the built-in Home Assistant [`radiotherm`](https://www.home-assistant.io/integrations/radiotherm/) integration for Radio Thermostat / 3M Filtrete WiFi thermostats (CT30, CT50, CT80, 3M-50, ...).

## What is extended compared to the built-in integration

| Area | Built-in | This component |
| --- | --- | --- |
| Climate | temperature, fan, presets (CT80), hold switch | same, plus `hold` / `override` state attributes |
| Hold behavior | hold switch only | optional **permanent hold on every temperature change** (options flow) |
| Temporary override | no | `set_temporary_temperature` service (`it_heat` / `it_cool` API) |
| Sensors | humidity inside climate entity (CT80) | separate **humidity** sensor (CT80) and **remote temperature** sensor |
| Remote sensor support | no | `set_remote_temp` / `clear_remote_temp` services |
| Schedule editing | no | `set_program` service (per-day heat/cool program) |
| Schedule reading | no | `get_program` service + Heat/Cool program diagnostic sensors |
| Settings snapshot | no | all configuration endpoints imported at setup; Settings diagnostic sensor + `get_settings` service |
| Time sync | automatic only | `sync_time` service |
| Raw API access | no | `raw_request` service against any local REST endpoint |

## Installation

### HACS (custom repository)

1. HACS → ⋮ → *Custom repositories*
2. Add `dgerson1/radiotherm` with category **Integration**
3. Install **Radio Thermostat (Extended)** and restart Home Assistant

### Manual

Copy `custom_components/radiotherm/` into the `custom_components/` directory of your Home Assistant configuration and restart.

## Configuration

Settings → Devices & Services → Add Integration → **Radio Thermostat (Extended)**, then enter the host name or IP of the thermostat. DHCP discovery is supported.

### Options

- **Hold temperature changes**: when enabled, every temperature set from Home Assistant also activates a permanent hold on the thermostat (the same behavior as the legacy `hold_temp: true` YAML option).

## Services

All services take one or more `entity_id` values of a Radio Thermostat climate entity.

### `radiotherm.sync_time`

Sync the Home Assistant clock to the thermostat. Note: syncing the time clears any active hold.

```yaml
service: radiotherm.sync_time
data:
  entity_id: climate.thermostat
```

### `radiotherm.set_remote_temp`

Report a remote temperature sensor to the thermostat (enables the thermostat's remote-temp mode).

```yaml
service: radiotherm.set_remote_temp
data:
  entity_id: climate.thermostat
  temp: 71.5
```

### `radiotherm.clear_remote_temp`

Disable remote-temp mode and return to the thermostat's internal sensor.

### `radiotherm.set_temporary_temperature`

Set an override target temperature that lasts until the next scheduled period (uses the `it_heat` / `it_cool` API fields, so it does not enable a permanent hold).

```yaml
service: radiotherm.set_temporary_temperature
data:
  entity_id: climate.thermostat
  temp: 72
```

### `radiotherm.set_program`

Write the 4-period program for one day. Periods given with fewer than 4 entries are padded by repeating the last period, as required by the device API.

```yaml
service: radiotherm.set_program
data:
  entity_id: climate.thermostat
  mode: heat          # heat | cool
  day: mon            # mon..sun
  periods:
    - {hour: 6,  minute: 0,  temp: 70}
    - {hour: 8,  minute: 30, temp: 62}
    - {hour: 17, minute: 0,  temp: 70}
    - {hour: 22, minute: 0,  temp: 62}
```

### `radiotherm.get_program`

Read the schedule currently stored on the thermostat. Omit `day` to read the whole week; with `day` only that day is fetched (`/tstat/program/{mode}/{day}`).

Each call fires a `radiotherm_program` event and updates the **Heat program** / **Cool program** diagnostic sensors (full week in the `program` attribute, state = time of last read).

Both schedules are also imported automatically from the thermostat during the initial setup of the integration, so the sensors are populated as soon as the device is set up. If the device is busy or unreachable at that moment, the import is skipped with a warning in the log and can be repeated any time with `get_program`.

```yaml
service: radiotherm.get_program
data:
  entity_id: climate.thermostat
  mode: heat          # heat | cool
  day: mon            # optional; omit for the whole week
```

```yaml
automation:
  triggers:
    - trigger: event
      event_type: radiotherm_program
  actions:
    - action: system_log.write
      data:
        message: "{{ trigger.event.data.program }}"
        level: info
```

### `radiotherm.get_settings`

Read all configuration endpoints of the thermostat (`/tstat/hvac_settings`, `/sys`, `/sys/network`, `/sys/mode`, `/tstat/led`, `/tstat/power`, `/cloud`). Endpoints that fail on a given model are skipped.

This import also runs automatically during the initial setup of the integration, populating the **Settings** diagnostic sensor (state = time of last read, `settings` attribute = the snapshot).

```yaml
service: radiotherm.get_settings
data:
  entity_id: climate.thermostat
```

The decoded snapshot is also fired as the `radiotherm_settings` event.

### `radiotherm.raw_request`

Call any endpoint of the thermostat's local REST API (`/tstat`, `/sys`, `/cloud`, `/tstat/program/heat/mon`, ...). The decoded JSON response is fired as the `radiotherm_raw_response` event on the event bus.

```yaml
service: radiotherm.raw_request
data:
  entity_id: climate.thermostat
  method: get         # get | post
  path: tstat/datalog
  payload: {}         # body for post calls
```

```yaml
automation:
  triggers:
    - trigger: event
      event_type: radiotherm_raw_response
  actions:
    - action: system_log.write
      data:
        message: "{{ trigger.event.data.response }}"
        level: info
```

## Entities

| Entity | Domain | Models | Notes |
| --- | --- | --- | --- |
| Thermostat | climate | all | attributes include `fan_action`, `hold`, `override`, and (CT80) `program_mode` |
| Hold | switch | all | permanent hold |
| Humidity | sensor | CT80 | relative humidity |
| Remote temperature | sensor | all | last value set via `set_remote_temp` |
| Heat program / Cool program | sensor | all | schedule last read via `get_program`, full week in attributes |
| Settings | sensor | all | snapshot of all configuration endpoints, read at setup |

## Schedule card (GUI)

`www/radiotherm-program-card.js` is a Lovelace card to view and edit the weekly schedule:

- Heat/Cool tabs, one collapsible row per day showing its 4 periods
- Edit periods with time and temperature inputs, add/remove periods, save per day (calls `set_program` and auto-refreshes with `get_program`)
- Refresh button re-reads the schedule from the thermostat

### Install

Nothing to do — the card is bundled with the integration and registered automatically: after (re)starting Home Assistant with the integration loaded, the card is available in every dashboard. Hard-refresh the browser once (Ctrl+Shift+R) after upgrading.

### Use

```yaml
type: custom:radiotherm-program-card
entity: climate.homestat
```

| Option | Default | Description |
| --- | --- | --- |
| `entity` | required | climate entity of the thermostat |
| `title` | `Thermostat schedule` | card title |
| `heat_entity` / `cool_entity` | auto-detected | override for the `*_program_heat` / `*_program_cool` sensor entity ids |

The card auto-detects the program sensors via the thermostat's device; overrides are only needed if you renamed them. The card file is served by Home Assistant at `/radiotherm-program-card.js`.

## Credits

Based on the Home Assistant core `radiotherm` integration and the [`radiotherm`](https://github.com/mhrivnak/radiotherm) Python library. Device API reference: *RadioThermostat CT50/Honeywell WiFi API V1.3*.
