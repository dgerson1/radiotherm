"""Services for the Radio Thermostat integration."""

import asyncio
import functools
import logging
from typing import Any

import voluptuous as vol

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .client import RadioThermClient, RadiothermTstatError
from .climate import round_temp
from .const import (
    ATTR_DAY,
    ATTR_HOUR,
    ATTR_METHOD,
    ATTR_MINUTE,
    ATTR_MODE,
    ATTR_PATH,
    ATTR_PAYLOAD,
    ATTR_PERIODS,
    ATTR_TEMP,
    COOL,
    DAYS,
    DOMAIN,
    EVENT_PROGRAM,
    EVENT_RAW_RESPONSE,
    EVENT_SETTINGS,
    REQUEST_PACE,
    WRITE_VERIFY_DELAY,
    DAY_READ_ATTEMPTS,
    HEAT,
    MAX_PERIODS,
    SERVICE_CLEAR_REMOTE_TEMP,
    SERVICE_GET_PROGRAM,
    SERVICE_GET_SETTINGS,
    SERVICE_RAW_REQUEST,
    SERVICE_SET_PROGRAM,
    SERVICE_SET_REMOTE_TEMP,
    SERVICE_SET_TEMPORARY_TEMPERATURE,
    SERVICE_SYNC_TIME,
    SETTINGS_ENDPOINTS,
)
from .coordinator import RadioThermUpdateCoordinator
from .util import async_set_time

_LOGGER = logging.getLogger(__name__)

ENTITY_SCHEMA = vol.Schema(
    {vol.Required(ATTR_ENTITY_ID): cv.entity_ids},
    extra=vol.ALLOW_EXTRA,
)

SET_REMOTE_TEMP_SCHEMA = ENTITY_SCHEMA.extend(
    {vol.Required(ATTR_TEMP): vol.All(vol.Coerce(float), vol.Range(-40, 127))}
)

SET_TEMPORARY_TEMP_SCHEMA = ENTITY_SCHEMA.extend(
    {vol.Required(ATTR_TEMP): vol.All(vol.Coerce(float), vol.Range(1, 99))}
)

SET_PROGRAM_SCHEMA = ENTITY_SCHEMA.extend(
    {
        vol.Required(ATTR_MODE): vol.In([HEAT, COOL]),
        vol.Required(ATTR_DAY): vol.In(DAYS),
        vol.Required(ATTR_PERIODS): vol.All(
            cv.ensure_list,
            vol.Length(min=1, max=MAX_PERIODS),
            [
                {
                    vol.Required(ATTR_HOUR): vol.All(
                        vol.Coerce(int), vol.Range(0, 23)
                    ),
                    vol.Required(ATTR_MINUTE): vol.All(
                        vol.Coerce(int), vol.Range(0, 59)
                    ),
                    vol.Required(ATTR_TEMP): vol.All(
                        vol.Coerce(float), vol.Range(1, 99)
                    ),
                }
            ],
        ),
    }
)

RAW_REQUEST_SCHEMA = ENTITY_SCHEMA.extend(
    {
        vol.Required(ATTR_PATH): vol.All(str, vol.Length(min=1, max=128)),
        vol.Required(ATTR_METHOD, default="get"): vol.In(["get", "post"]),
        vol.Optional(ATTR_PAYLOAD, default={}): dict,
    }
)

GET_PROGRAM_SCHEMA = ENTITY_SCHEMA.extend(
    {
        vol.Required(ATTR_MODE): vol.In([HEAT, COOL]),
        vol.Optional(ATTR_DAY): vol.In(DAYS),
    }
)


class RadiothermServiceError(HomeAssistantError):
    """Error raised by a radiotherm service call."""


def _get_coordinator(
    hass: HomeAssistant, entity_id: str
) -> RadioThermUpdateCoordinator:
    """Resolve the coordinator that owns an entity."""
    registry = er.async_get(hass)
    registry_entry = registry.async_get(entity_id)
    if registry_entry is None or registry_entry.platform != DOMAIN:
        raise RadiothermServiceError(f"{entity_id} is not a {DOMAIN} entity")
    if registry_entry.config_entry_id is None:
        raise RadiothermServiceError(f"{entity_id} has no config entry")
    coordinator = hass.data.get(DOMAIN, {}).get(registry_entry.config_entry_id)
    if coordinator is None:
        entry_state = "unknown"
        config_entry = hass.config_entries.async_get_entry(
            registry_entry.config_entry_id
        )
        if config_entry is not None:
            entry_state = str(config_entry.state)
        raise RadiothermServiceError(
            f"{entity_id} belongs to a {DOMAIN} config entry whose device "
            f"setup has not completed yet (entry state: {entry_state}); the "
            "thermostat may be unreachable, try again in a moment"
        )
    return coordinator


def _for_each_entity(
    hass: HomeAssistant, call: ServiceCall
) -> list[RadioThermUpdateCoordinator]:
    """Resolve the coordinators for all entities in a service call."""
    coordinators: list[RadioThermUpdateCoordinator] = []
    for entity_id in call.data[ATTR_ENTITY_ID]:
        coordinator = _get_coordinator(hass, entity_id)
        if coordinator not in coordinators:
            coordinators.append(coordinator)
    return coordinators


def _program_tuples(periods: list[dict[str, Any]]) -> list[tuple[int, int, Any]]:
    """Normalize periods to comparable (hour, minute, temp) tuples."""
    return [
        (int(p[ATTR_HOUR]), int(p[ATTR_MINUTE]), round_temp(p[ATTR_TEMP]))
        for p in periods
    ]


def _flat_day_program(periods: list[dict[str, Any]]) -> list[int]:
    """Build the flat [minutes, temp, ...] payload the API documents.

    Times are minutes from the start of the day; up to 4 periods per day.
    """
    flat: list[int] = []
    for period in periods[:MAX_PERIODS]:
        flat.append(int(period[ATTR_HOUR]) * 60 + int(period[ATTR_MINUTE]))
        flat.append(int(round_temp(period[ATTR_TEMP])))
    while len(flat) < MAX_PERIODS * 2:
        flat += flat[-2:]
    return flat


async def _set_day_program(
    client: RadioThermClient, mode: str, day: str, periods: list[dict[str, Any]]
) -> None:
    """Write a day program, verifying the device stored it.

    Per the API docs the payload is {"<day-number>": [flat pairs]} posted
    to tstat/program/<mode>/<day>, and the day number must match the day
    in the URL.
    """
    wanted = _program_tuples(list(periods))
    payload = {str(DAYS.index(day)): _flat_day_program(list(periods))}
    try:
        await client.async_post_checked(f"tstat/program/{mode}/{day}", payload)
    except (RadiothermTstatError, TimeoutError, OSError, ValueError) as ex:
        raise RadiothermServiceError(
            f"{mode}/{day} program write failed: {ex}"
        ) from ex
    url = f"tstat/program/{mode}/{day}"
    for attempt in range(3):
        await asyncio.sleep(WRITE_VERIFY_DELAY if attempt == 0 else REQUEST_PACE)
        try:
            raw = await _raw_request(client, "get", url, {})
        except (
            RadiothermTstatError,
            RadiothermServiceError,
            TimeoutError,
            OSError,
        ) as ex:
            _LOGGER.debug("%s/%s verify read failed: %s", mode, day, ex)
            continue
        if isinstance(raw, dict) and "error" in raw:
            _LOGGER.debug("%s/%s verify read was busy: %s", mode, day, raw)
            continue
        readback = _periods_from_day(raw)
        if not readback:
            continue
        if _program_tuples(readback)[: len(wanted)] != wanted:
            _LOGGER.warning(
                "%s/%s program readback does not match after write: %s",
                mode,
                day,
                _preview(readback),
            )
        return
    _LOGGER.info(
        "%s/%s program could not be verified after write (device busy or "
        "slow); the card will show the stored schedule after the next "
        "refresh",
        mode,
        day,
    )


async def _raw_request(
    client: RadioThermClient, method: str, path: str, payload: dict[str, Any]
) -> Any:
    """Perform a raw request against the thermostat REST API."""
    try:
        if method == "post":
            return await client.async_post(path, payload)
        return await client.async_get(path)
    except ValueError as ex:
        raise RadiothermServiceError(str(ex)) from ex


async def _fetch_settings(client: RadioThermClient) -> dict[str, Any]:
    """Read the configuration endpoints from the thermostat."""
    settings: dict[str, Any] = {}
    for index, (key, path) in enumerate(SETTINGS_ENDPOINTS.items()):
        if index:
            await asyncio.sleep(REQUEST_PACE)
        try:
            settings[key] = await _raw_request(client, "get", path, {})
        except (
            RadiothermTstatError,
            RadiothermServiceError,
            TimeoutError,
            OSError,
        ):
            continue
    return settings


async def _set_temporary_auto(
    client: RadioThermClient, temperature: float
) -> None:
    """Set temporary temperatures for both heat and cool in auto mode."""
    await client.async_post_checked("tstat", {"it_heat": temperature})
    await client.async_post_checked("tstat", {"it_cool": temperature})


def _preview(value: Any, limit: int = 400) -> str:
    """Return a truncated repr for diagnostics."""
    try:
        return repr(value)[:limit]
    except Exception:
        return "<unrepresentable>"


def _periods_from_day(day_data: Any) -> list[dict[str, Any]]:
    """Convert a raw device program day into a list of periods."""
    if isinstance(day_data, dict):
        hours = day_data.get("hour") or []
        minutes = day_data.get("minutes") or day_data.get("minute") or []
        temps = day_data.get("temp") or day_data.get("tstop") or []
        return [
            {
                ATTR_HOUR: hours[index],
                ATTR_MINUTE: minutes[index],
                ATTR_TEMP: temps[index],
            }
            for index in range(min(len(hours), len(minutes), len(temps)))
        ]
    if isinstance(day_data, list) and day_data and all(
        isinstance(entry, (int, float)) for entry in day_data
    ):
        periods: list[dict[str, Any]] = []
        for index in range(0, len(day_data) - 1, 2):
            minutes = int(day_data[index])
            periods.append(
                {
                    ATTR_HOUR: minutes // 60,
                    ATTR_MINUTE: minutes % 60,
                    ATTR_TEMP: day_data[index + 1],
                }
            )
        return periods
    if isinstance(day_data, list):
        periods = []
        for entry in day_data:
            if isinstance(entry, dict):
                hour = entry.get("hour")
                minute = entry.get("minute", entry.get("minutes"))
                temp = entry.get("temp")
                if hour is None or minute is None:
                    continue
                periods.append(
                    {ATTR_HOUR: hour, ATTR_MINUTE: minute, ATTR_TEMP: temp}
                )
            elif isinstance(entry, (list, tuple)) and len(entry) >= 3:
                periods.append(
                    {
                        ATTR_HOUR: entry[0],
                        ATTR_MINUTE: entry[1],
                        ATTR_TEMP: entry[2],
                    }
                )
        return periods
    return []


async def _fetch_day_program(
    client: RadioThermClient, mode: str, day: str
) -> list[dict[str, Any]]:
    """Read the stored program for a single day from the thermostat."""
    raw: Any = None
    for attempt in range(DAY_READ_ATTEMPTS):
        try:
            raw = await _raw_request(client, "get", f"tstat/program/{mode}/{day}", {})
        except (
            RadiothermTstatError,
            RadiothermServiceError,
            TimeoutError,
            OSError,
        ) as ex:
            _LOGGER.debug("%s/%s program read failed: %s", mode, day, ex)
            return []
        if not (isinstance(raw, dict) and "error" in raw):
            break
        if attempt + 1 < DAY_READ_ATTEMPTS:
            await asyncio.sleep(REQUEST_PACE)
        else:
            _LOGGER.warning(
                "%s/%s program read returned an error after %d attempts: %s",
                mode,
                day,
                DAY_READ_ATTEMPTS,
                raw,
            )
            return []
    if isinstance(raw, dict) and not any(
        key in raw for key in ("hour", "minutes", "minute", "temp", "tstop")
    ):
        # Per the API docs a single-day read is also day-keyed, e.g.
        # {"0": [minutes, temp, ...]}.
        nested = [
            value for value in raw.values() if isinstance(value, (list, dict))
        ]
        raw = nested[0] if nested else {}
    periods = _periods_from_day(raw)
    if not periods and raw:
        _LOGGER.warning(
            "%s/%s program read returned data but no usable periods: %s",
            mode,
            day,
            _preview(raw),
        )
    return periods


async def _fetch_program(
    client: RadioThermClient, mode: str, day: str | None
) -> dict[str, list[dict[str, Any]]]:
    """Read the stored program from the thermostat."""
    if day is not None:
        return {day: await _fetch_day_program(client, mode, day)}
    try:
        week = await client.async_get_checked(f"tstat/program/{mode}") or {}
    except (RadiothermTstatError, TimeoutError, OSError) as ex:
        _LOGGER.debug("%s week program read failed, using per-day reads: %s", mode, ex)
        week = None
    if isinstance(week, dict):
        result = {}
        for index, entry_day in enumerate(DAYS):
            day_data = week.get(str(index)) or week.get(entry_day) or {}
            result[entry_day] = _periods_from_day(day_data)
        if week and not any(result.values()):
            _LOGGER.warning(
                "Program %s week read returned data but no usable periods: %s",
                mode,
                _preview(week),
            )
        return result
    week_by_day: dict[str, list[dict[str, Any]]] = {}
    for index, entry_day in enumerate(DAYS):
        if index:
            await asyncio.sleep(REQUEST_PACE)
        week_by_day[entry_day] = await _fetch_day_program(client, mode, entry_day)
    return week_by_day


async def async_handle_sync_time(hass: HomeAssistant, call: ServiceCall) -> None:
    """Sync the Home Assistant time to the thermostat."""
    for coordinator in _for_each_entity(hass, call):
        await async_set_time(coordinator.init_data.client)
        await coordinator.async_request_refresh()


async def async_handle_set_remote_temp(hass: HomeAssistant, call: ServiceCall) -> None:
    """Set the remote temperature reported to the thermostat."""
    for coordinator in _for_each_entity(hass, call):
        temperature = round_temp(call.data[ATTR_TEMP])
        await coordinator.init_data.client.async_post_checked(
            "tstat/remote_temp", {"rem_temp": temperature}
        )
        coordinator.remote_temp = temperature
        await coordinator.async_request_refresh()


async def async_handle_clear_remote_temp(
    hass: HomeAssistant, call: ServiceCall
) -> None:
    """Clear the remote temperature mode on the thermostat."""
    for coordinator in _for_each_entity(hass, call):
        await coordinator.init_data.client.async_post_checked(
            "tstat/remote_temp", {"rem_mode": 0}
        )
        coordinator.remote_temp = None
        await coordinator.async_request_refresh()


async def async_handle_set_temporary_temperature(
    hass: HomeAssistant, call: ServiceCall
) -> None:
    """Set an indefinite temporary (override) temperature on the thermostat."""
    temperature = round_temp(call.data[ATTR_TEMP])
    for coordinator in _for_each_entity(hass, call):
        tmode = coordinator.data.tstat["tmode"]
        if tmode == 1:
            payload = {"it_heat": temperature}
        elif tmode == 2:
            payload = {"it_cool": temperature}
        elif tmode == 3:
            payload = None
        else:
            raise RadiothermServiceError(
                "Cannot set a temporary temperature while the thermostat is off"
            )
        client = coordinator.init_data.client
        if payload is None:
            await _set_temporary_auto(client, temperature)
        else:
            await client.async_post_checked("tstat", payload)
        await coordinator.async_request_refresh()


async def async_handle_set_program(hass: HomeAssistant, call: ServiceCall) -> None:
    """Set the program for a day on the thermostat."""
    mode = call.data[ATTR_MODE]
    day = call.data[ATTR_DAY]
    periods = call.data[ATTR_PERIODS]
    for coordinator in _for_each_entity(hass, call):
        await _set_day_program(coordinator.init_data.client, mode, day, periods)
        await coordinator.async_request_refresh()


def _merge_program(
    mode: str,
    old: Any,
    new: dict[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    """Keep previously read day programs when a refresh read came back empty.

    A single busy day read (the device answers {"error": -1} while it is
    working) must not wipe a day that was read successfully earlier.
    """
    if not isinstance(old, dict):
        return new
    merged = dict(new)
    for day, periods in old.items():
        if periods and not merged.get(day):
            _LOGGER.debug(
                "Program %s %s read came back empty; keeping the previously "
                "stored schedule",
                mode,
                day,
            )
            merged[day] = periods
    return merged


async def async_fetch_program(
    hass: HomeAssistant, coordinator: RadioThermUpdateCoordinator, mode: str
) -> dict[str, list[dict[str, Any]]]:
    """Read the stored week program for a mode from the thermostat."""
    program = await _fetch_program(coordinator.init_data.client, mode, None)
    program = _merge_program(
        mode, coordinator.program.get(mode, {}).get("week"), program
    )
    coordinator.program[mode] = {
        "week": program,
        "fetched_at": dt_util.now().isoformat(timespec="seconds"),
    }
    return program


async def async_handle_get_program(hass: HomeAssistant, call: ServiceCall) -> None:
    """Read the stored program from the thermostat."""
    mode = call.data[ATTR_MODE]
    day = call.data.get(ATTR_DAY)
    for coordinator in _for_each_entity(hass, call):
        if day is None:
            program = await async_fetch_program(hass, coordinator, mode)
        else:
            program = await _fetch_program(coordinator.init_data.client, mode, day)
            program = _merge_program(
                mode, coordinator.program.get(mode, {}).get("week"), program
            )
            coordinator.program[mode] = {
                "week": program,
                "fetched_at": dt_util.now().isoformat(timespec="seconds"),
            }
        hass.bus.async_fire(
            EVENT_PROGRAM,
            {
                ATTR_ENTITY_ID: call.data[ATTR_ENTITY_ID],
                ATTR_MODE: mode,
                ATTR_DAY: day,
                "program": program,
            },
        )
        coordinator.async_set_updated_data(coordinator.data)


async def async_fetch_settings(
    hass: HomeAssistant, coordinator: RadioThermUpdateCoordinator
) -> dict[str, Any]:
    """Read all configuration endpoints from the thermostat."""
    settings = await _fetch_settings(coordinator.init_data.client)
    coordinator.settings = {
        "settings": settings,
        "fetched_at": dt_util.now().isoformat(timespec="seconds"),
    }
    return settings


async def async_handle_get_settings(
    hass: HomeAssistant, call: ServiceCall
) -> None:
    """Read all configuration endpoints from the thermostat."""
    for coordinator in _for_each_entity(hass, call):
        settings = await async_fetch_settings(hass, coordinator)
        hass.bus.async_fire(
            EVENT_SETTINGS,
            {
                ATTR_ENTITY_ID: call.data[ATTR_ENTITY_ID],
                "settings": settings,
            },
        )
        coordinator.async_set_updated_data(coordinator.data)


async def async_handle_raw_request(hass: HomeAssistant, call: ServiceCall) -> None:
    """Perform a raw request against the thermostat REST API."""
    method = call.data[ATTR_METHOD]
    path = call.data[ATTR_PATH]
    payload = call.data[ATTR_PAYLOAD]
    for coordinator in _for_each_entity(hass, call):
        result = await _raw_request(
            coordinator.init_data.client, method, path, payload
        )
        hass.bus.async_fire(
            EVENT_RAW_RESPONSE,
            {
                ATTR_ENTITY_ID: call.data[ATTR_ENTITY_ID],
                ATTR_METHOD: method,
                ATTR_PATH: path,
                ATTR_PAYLOAD: payload,
                "response": result,
            },
        )
        await coordinator.async_request_refresh()


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Set up the radiotherm services."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_SYNC_TIME,
        functools.partial(async_handle_sync_time, hass),
        schema=ENTITY_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_REMOTE_TEMP,
        functools.partial(async_handle_set_remote_temp, hass),
        schema=SET_REMOTE_TEMP_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CLEAR_REMOTE_TEMP,
        functools.partial(async_handle_clear_remote_temp, hass),
        schema=ENTITY_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_TEMPORARY_TEMPERATURE,
        functools.partial(async_handle_set_temporary_temperature, hass),
        schema=SET_TEMPORARY_TEMP_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_PROGRAM,
        functools.partial(async_handle_set_program, hass),
        schema=SET_PROGRAM_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_PROGRAM,
        functools.partial(async_handle_get_program, hass),
        schema=GET_PROGRAM_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_SETTINGS,
        functools.partial(async_handle_get_settings, hass),
        schema=ENTITY_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RAW_REQUEST,
        functools.partial(async_handle_raw_request, hass),
        schema=RAW_REQUEST_SCHEMA,
    )
