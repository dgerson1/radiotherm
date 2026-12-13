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
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"radiotherm {self.init_data.name}",
            update_interval=UPDATE_INTERVAL,
        )

    @override
    async def _async_update_data(self) -> RadioThermUpdate:
        """Update data from the thermostat."""
        try:
            return await async_get_data(self.hass, self.init_data.tstat)
        except (RadiothermTstatError, AttributeError) as ex:
            # The device answers with an error payload while it is busy,
            # e.g. during a heating/cooling cycle; keep the last state.
            if self.data is None:
                msg = f"{self._description} was busy (invalid value returned): {ex}"
                raise UpdateFailed(msg) from ex
            _LOGGER.debug(
                "%s was busy, keeping previous data: %s", self._description, ex
            )
            return self.data
        except TimeoutError as ex:
            msg = f"{self._description}) timed out waiting for a response: {ex}"
            raise UpdateFailed(msg) from ex
        except (OSError, URLError) as ex:
            msg = f"{self._description} connection error: {ex}"
            raise UpdateFailed(msg) from ex
