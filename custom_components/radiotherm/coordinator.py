"""Coordinator for radiotherm."""

from datetime import timedelta
import logging
from typing import Any, override
from urllib.error import URLError

from radiotherm.validate import RadiothermTstatError

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .data import RadioThermInitData, RadioThermUpdate, async_get_data

type RadioThermConfigEntry = ConfigEntry[RadioThermUpdateCoordinator]

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(seconds=15)
MAX_UPDATE_INTERVAL = timedelta(seconds=240)


class RadioThermUpdateCoordinator(DataUpdateCoordinator[RadioThermUpdate]):
    """DataUpdateCoordinator to gather data for radio thermostats."""

    config_entry: RadioThermConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: RadioThermConfigEntry,
        init_data: RadioThermInitData,
    ) -> None:
        """Initialize DataUpdateCoordinator."""
        self.init_data = init_data
        self._description = f"{init_data.name} ({init_data.host})"
        self.remote_temp: float | None = None
        self.program: dict[str, dict[str, Any]] = {}
        self.settings: dict[str, Any] = {}
        self.backoff_count = 0
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"radiotherm {self.init_data.name}",
            update_interval=UPDATE_INTERVAL,
        )

    def _back_off(self) -> None:
        """Slow down polling after a failed update; the device is slow."""
        self.backoff_count += 1
        if self.update_interval is None:
            return
        doubled = self.update_interval * 2
        self.update_interval = min(doubled, MAX_UPDATE_INTERVAL)
        _LOGGER.debug(
            "%s polling backed off to %s (x%d)",
            self._description,
            self.update_interval,
            self.backoff_count,
        )
        if self.data is not None:
            self.async_set_updated_data(self.data)

    @override
    async def _async_update_data(self) -> RadioThermUpdate:
        """Update data from the thermostat."""
        try:
            data = await async_get_data(self.hass, self.init_data.tstat)
        except (RadiothermTstatError, AttributeError) as ex:
            # The device answers with an error payload while it is busy,
            # e.g. during a heating/cooling cycle; keep the last state.
            self._back_off()
            if self.data is None:
                msg = f"{self._description} was busy (invalid value returned): {ex}"
                raise UpdateFailed(msg) from ex
            _LOGGER.debug(
                "%s was busy, keeping previous data: %s", self._description, ex
            )
            return self.data
        except TimeoutError as ex:
            self._back_off()
            msg = f"{self._description} timed out waiting for a response: {ex}"
            raise UpdateFailed(msg) from ex
        except (OSError, URLError) as ex:
            self._back_off()
            msg = f"{self._description} connection error: {ex}"
            raise UpdateFailed(msg) from ex
        self.update_interval = UPDATE_INTERVAL
        self.backoff_count = 0
        return data
