"""The Radio Thermostat integration data."""

from dataclasses import dataclass
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import RadioThermClient


@dataclass
class RadioThermUpdate:
    """An update from a Radio Thermostat device."""

    tstat: dict[str, Any]
    humidity: int | None


@dataclass
class RadioThermInitData:
    """An data needed to init the integration."""

    client: RadioThermClient
    host: str
    name: str
    mac: str
    model: str | None
    fw_version: str | None
    api_version: int | None

    @property
    def is_ct80(self) -> bool:
        """Return whether the device is a CT80 (humidity, presets, circulate)."""
        return bool(self.model) and "CT80" in self.model


async def async_get_init_data(hass: HomeAssistant, host: str) -> RadioThermInitData:
    """Get the RadioInitData."""
    client = RadioThermClient(async_get_clientsession(hass), host)
    name = await client.async_get_checked("sys/name", "name")
    sys_info = await client.async_get_checked("sys")
    mac = dr.format_mac(sys_info["uuid"])
    model = await client.async_get_checked("tstat/model", "model")
    return RadioThermInitData(
        client,
        host,
        name,
        mac,
        model,
        sys_info.get("fw_version"),
        sys_info.get("api_version"),
    )


async def async_get_data(
    client: RadioThermClient, model: str | None
) -> RadioThermUpdate:
    """Fetch the data from the thermostat.

    Radio thermostats are very slow and crash under request bursts, so
    only /tstat (plus humidity for CT80 models) is polled here.
    """
    tstat = await client.async_get_tstat()
    humidity: int | None = None
    if model and "CT80" in model:
        humidity = await client.async_get_checked("tstat/humidity", "humidity")
    return RadioThermUpdate(tstat, humidity)
