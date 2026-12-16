"""Coordinator for radiotherm."""

from datetime import timedelta
import logging
import time
from typing import Any, override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import RadiothermTstatError
from .data import RadioThermInitData, RadioThermUpdate, async_get_data

type RadioThermConfigEntry = ConfigEntry[RadioThermUpdateCoordinator]

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(seconds=15)
MAX_UPDATE_INTERVAL = timedelta(seconds=240)
# Brief timeouts and busy answers keep the last known data so statistics
# do not gap, but a device that has produced no fresh data for this long
# is considered down and its entities are marked unavailable.
DEVICE_FAILURE_TIMEOUT = 300


def _plausible_humidity(value: Any) -> bool:
    """Return whether a humidity reading is believable.

    The device answers 0 (not an error payload) when it is busy, and 0%
    indoor humidity is not physical, so it must not reach statistics.
    """
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and 0 < value <= 100
    )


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
        self._last_success: float | None = None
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

    def _prolonged_failure(self) -> bool:
        """Return whether the device has been silent far too long."""
        return (
            self._last_success is not None
            and time.monotonic() - self._last_success >= DEVICE_FAILURE_TIMEOUT
        )

    @override
    async def _async_update_data(self) -> RadioThermUpdate:
        """Update data from the thermostat."""
        try:
            data = await async_get_data(self.init_data.client, self.init_data.model)
        except RadiothermTstatError as ex:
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
            if self.data is not None and not self._prolonged_failure():
                _LOGGER.warning(
                    "%s timed out waiting for a response; keeping previous "
                    "data so statistics do not gap: %s",
                    self._description,
                    ex,
                )
                return self.data
            msg = f"{self._description} timed out waiting for a response: {ex}"
            if self.data is not None:
                msg = (
                    f"{self._description} has not produced fresh data for "
                    f"over {DEVICE_FAILURE_TIMEOUT}s; marking entities "
                    f"unavailable until it responds again: {ex}"
                )
                _LOGGER.error(msg)
            raise UpdateFailed(msg) from ex
        except OSError as ex:
            self._back_off()
            if self.data is not None and not self._prolonged_failure():
                _LOGGER.warning(
                    "%s connection error; keeping previous data so statistics "
                    "do not gap: %s",
                    self._description,
                    ex,
                )
                return self.data
            msg = f"{self._description} connection error: {ex}"
            if self.data is not None:
                msg = (
                    f"{self._description} has not produced fresh data for "
                    f"over {DEVICE_FAILURE_TIMEOUT}s; marking entities "
                    f"unavailable until it responds again: {ex}"
                )
                _LOGGER.error(msg)
            raise UpdateFailed(msg) from ex
        data = self._validated_humidity(data)
        self._last_success = time.monotonic()
        self.update_interval = UPDATE_INTERVAL
        self.backoff_count = 0
        return data

    def _validated_humidity(self, data: RadioThermUpdate) -> RadioThermUpdate:
        """Reject implausible humidity readings (the device reports 0 while busy)."""
        if _plausible_humidity(data.humidity):
            return data
        previous = self.data.humidity if self.data is not None else None
        if not _plausible_humidity(previous):
            previous = None
        if self.init_data.is_ct80:
            _LOGGER.warning(
                "%s reported implausible humidity %s; keeping %s",
                self._description,
                data.humidity,
                previous if previous is not None else "no value",
            )
        return RadioThermUpdate(data.tstat, previous)
