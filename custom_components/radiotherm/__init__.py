"""The Radio Thermostat integration."""

import asyncio
import json
import logging
import shutil
import time
from collections.abc import Coroutine
from pathlib import Path
from typing import Any
from urllib.error import URLError

from radiotherm.validate import RadiothermTstatError

from homeassistant.components import frontend
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import start as ha_start
from homeassistant.loader import async_get_integration

from . import services
from .const import COOL, DOMAIN, HEAT, IMPORT_DELAY, REQUEST_PACE, STARTED_WAIT_TIMEOUT
from .coordinator import RadioThermConfigEntry, RadioThermUpdateCoordinator
from .data import async_get_init_data
from .util import async_set_time

_LOGGER = logging.getLogger(__name__)

try:
    from homeassistant.components.http import StaticPathConfig
except ImportError:
    StaticPathConfig = None

PLATFORMS: list[Platform] = [Platform.CLIMATE, Platform.SENSOR, Platform.SWITCH]

SETUP_TIMEOUT = 60
SETUP_RETRY_MIN = 10
SETUP_RETRY_MAX = 300
_setup_tasks: dict[str, asyncio.Task] = {}

CARD_FILENAME = "radiotherm-program-card.js"
CARD_URL = "/radiotherm-www/" + CARD_FILENAME
LOCAL_CARD_URL = "/local/" + CARD_FILENAME


def _card_version() -> str:
    """Return the integration version, used to cache-bust the card URL."""
    try:
        manifest = json.loads((Path(__file__).parent / "manifest.json").read_text())
        return manifest["version"]
    except (OSError, ValueError, KeyError):
        return "0"


def _copy_card(source: Path, target: Path) -> None:
    """Copy the card file into the www directory, if needed."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() or target.read_bytes() != source.read_bytes():
        shutil.copyfile(source, target)


async def _async_register_lovelace_resource(
    hass: HomeAssistant, url: str
) -> bool:
    """Register the card as a Lovelace resource (storage-mode dashboards)."""
    lovelace = hass.data.get("lovelace")
    if lovelace is None:
        return False
    if isinstance(lovelace, dict):
        resources = lovelace.get("resources")
    else:
        resources = getattr(lovelace, "resources", None)
    if resources is None:
        return False
    base = url.split("?", 1)[0]
    try:
        load = getattr(resources, "async_load", None)
        if load is not None:
            await load()
        stale = [
            item
            for item in resources.async_items()
            if isinstance(item, dict)
            and str(item.get("url", "")).split("?", 1)[0] == base
        ]
        if any(str(item.get("url", "")) == url for item in stale):
            _LOGGER.debug("Lovelace resource for %s is already current", url)
            return True
        for item in stale:
            item_id = item.get("id")
            if item_id is not None:
                await resources.async_delete_item(item_id)
        if stale:
            _LOGGER.info(
                "Replaced %d stale Lovelace resource entr%s for %s",
                len(stale),
                "y" if len(stale) == 1 else "ies",
                base,
            )
        await resources.async_create_item({"res_type": "module", "url": url})
    except Exception as ex:
        _LOGGER.debug("Unable to register the Lovelace resource: %s", ex)
        return False
    _LOGGER.info("Registered program card as a Lovelace resource: %s", url)
    return True


async def _register_program_card(hass: HomeAssistant) -> None:
    """Serve the program card from the integration and register it."""
    source = Path(__file__).parent / "www" / CARD_FILENAME
    if not await hass.async_add_executor_job(source.exists):
        _LOGGER.warning(
            "Program card source file not found at %s; the installation is "
            "incomplete",
            source,
        )
        return
    version = await hass.async_add_executor_job(_card_version)
    url = f"{CARD_URL}?v={version}"
    try:
        if StaticPathConfig is None:
            raise ImportError("StaticPathConfig is unavailable")
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL.rsplit("/", 1)[0], str(source.parent), False)]
        )
        _LOGGER.info("Program card served from %s", url)
    except (AttributeError, TypeError, ImportError) as ex:
        _LOGGER.warning(
            "Could not serve the card from %s: %s; falling back to %s",
            CARD_URL,
            ex,
            LOCAL_CARD_URL,
        )
        target = Path(hass.config.path("www")) / CARD_FILENAME
        try:
            await hass.async_add_executor_job(_copy_card, source, target)
        except Exception as copy_ex:
            _LOGGER.warning("Unable to install the program card: %s", copy_ex)
            return
        url = f"{LOCAL_CARD_URL}?v={version}"
        _LOGGER.info("Program card installed at %s (served from %s)", target, url)
    try:
        frontend.add_extra_js_url(hass, url)
    except (AttributeError, TypeError, KeyError) as ex:
        _LOGGER.warning(
            "Could not auto-load %s with the frontend: %s. Add it manually via "
            "Settings > Dashboards > Resources as a JavaScript module",
            url,
            ex,
        )
    if not await _async_register_lovelace_resource(hass, url):
        _LOGGER.info(
            "Card not auto-registered with Lovelace; if it still does not load, "
            "add %s manually via Settings > Dashboards > Resources as a "
            "JavaScript module",
            url,
        )


async def _async_call_or_raise_not_ready[_T](
    coro: Coroutine[Any, Any, _T], host: str
) -> _T:
    """Call a coro or raise ConfigEntryNotReady."""
    try:
        return await coro
    except (RadiothermTstatError, AttributeError) as ex:
        msg = f"{host} was busy (invalid value returned): {ex}"
        raise ConfigEntryNotReady(msg) from ex
    except TimeoutError as ex:
        msg = f"{host} timed out waiting for a response: {ex}"
        raise ConfigEntryNotReady(msg) from ex
    except (OSError, URLError) as ex:
        msg = f"{host} connection error: {ex}"
        raise ConfigEntryNotReady(msg) from ex


async def _async_import_device_state(
    hass: HomeAssistant, coordinator: RadioThermUpdateCoordinator, host: str
) -> None:
    """Read the slow program and settings endpoints in the background."""
    # Let the thermostat settle after the HA startup request burst; a rapid
    # sequence of requests can crash these devices.
    await asyncio.sleep(IMPORT_DELAY)
    # Only set the time if the thermostat is
    # not in hold mode since setting the time
    # clears the hold for some strange design
    # choice
    if coordinator.data is not None and not coordinator.data.tstat["hold"]:
        try:
            await async_set_time(hass, coordinator.init_data.tstat)
        except (
            AttributeError,
            RadiothermTstatError,
            TimeoutError,
            URLError,
            OSError,
        ) as ex:
            _LOGGER.warning("Unable to set the time on %s: %s", host, ex)

    for mode in (HEAT, COOL):
        await asyncio.sleep(REQUEST_PACE)
        try:
            await services.async_fetch_program(hass, coordinator, mode)
        except (
            AttributeError,
            RadiothermTstatError,
            TimeoutError,
            URLError,
            OSError,
        ) as ex:
            _LOGGER.warning("Unable to read %s program from %s: %s", mode, host, ex)

    await asyncio.sleep(REQUEST_PACE)
    try:
        await services.async_fetch_settings(hass, coordinator)
    except (
        AttributeError,
        RadiothermTstatError,
        TimeoutError,
        URLError,
        OSError,
    ) as ex:
        _LOGGER.warning("Unable to read settings from %s: %s", host, ex)


async def _async_wait_started(hass: HomeAssistant) -> None:
    """Wait until Home Assistant has finished starting up."""
    if hass.state is CoreState.running:
        return
    started = asyncio.Event()
    try:
        ha_start.async_at_started(hass, lambda _hass: started.set())
    except (AttributeError, TypeError) as ex:
        _LOGGER.debug("async_at_started unavailable: %s", ex)
        return
    t0 = time.monotonic()
    try:
        await asyncio.wait_for(started.wait(), timeout=STARTED_WAIT_TIMEOUT)
    except TimeoutError:
        _LOGGER.warning(
            "Home Assistant did not report startup completion within %ds; "
            "reading the thermostat anyway",
            STARTED_WAIT_TIMEOUT,
        )
    else:
        _LOGGER.info(
            "Home Assistant startup finished; waited %.1fs for the started event",
            time.monotonic() - t0,
        )


async def _async_setup_device(hass: HomeAssistant, entry: RadioThermConfigEntry) -> None:
    """Contact the thermostat and finish setup once Home Assistant is started."""
    host = entry.data[CONF_HOST]
    device_t0 = time.monotonic()
    await _async_wait_started(hass)
    attempt = 0
    while True:
        try:
            async with asyncio.timeout(SETUP_TIMEOUT):
                init_coro = async_get_init_data(hass, host)
                init_data = await _async_call_or_raise_not_ready(init_coro, host)
                coordinator = RadioThermUpdateCoordinator(hass, entry, init_data)
                hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
                entry.runtime_data = coordinator
                await coordinator.async_refresh()
                if coordinator.data is None:
                    raise ConfigEntryNotReady(
                        f"{host} did not return data on the first refresh"
                    )
            break
        except Exception as ex:
            hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
            entry.runtime_data = None
            delay = min(SETUP_RETRY_MIN * 2**attempt, SETUP_RETRY_MAX)
            attempt += 1
            _LOGGER.warning(
                "%s is not ready (%s); retrying in %d seconds", host, ex, delay
            )
            await asyncio.sleep(delay)
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        entry.async_on_unload(entry.add_update_listener(_async_update_listener))
        _setup_tasks.pop(entry.entry_id, None)
        entry.async_create_background_task(
            hass,
            _async_import_device_state(hass, coordinator, host),
            name="radiotherm_initial_import",
        )
        _LOGGER.info(
            "%s is ready; radiotherm entities are now available "
            "(device setup took %.1fs)",
            host,
            time.monotonic() - device_t0,
        )
    except Exception as ex:
        _LOGGER.error(
            "Unable to set up the radiotherm platforms for %s: %s", host, ex
        )


async def async_setup_entry(hass: HomeAssistant, entry: RadioThermConfigEntry) -> None:
    """Set up Radio Thermostat from a config entry without device I/O."""
    services.async_setup_services(hass)
    host = entry.data[CONF_HOST]
    _LOGGER.info("Setting up %s for %s", entry.title, host)
    task = entry.async_create_background_task(
        hass,
        _async_setup_device(hass, entry),
        name="radiotherm_device_setup",
    )
    _setup_tasks[entry.entry_id] = task


async def _async_update_listener(
    hass: HomeAssistant, entry: RadioThermConfigEntry
) -> None:
    """Handle options update."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: RadioThermConfigEntry) -> None:
    """Unload a config entry."""
    setup_task = _setup_tasks.pop(entry.entry_id, None)
    if setup_task is not None and not setup_task.done():
        setup_task.cancel()
    await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Set up the Radio Thermostat integration."""
    services.async_setup_services(hass)
    try:
        integration = await async_get_integration(hass, DOMAIN)
        version = integration.version or "unknown"
    except Exception:
        version = "unknown"
    _LOGGER.info("Radio Thermostat (Extended) version %s starting", version)
    try:
        await _register_program_card(hass)
    except Exception as ex:
        _LOGGER.warning("Program card setup failed: %s", ex)
    return True
