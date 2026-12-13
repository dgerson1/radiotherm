"""Support for radiotherm sensors."""

from typing import override

import radiotherm

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import RadioThermConfigEntry, RadioThermUpdateCoordinator
from .entity import RadioThermostatEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RadioThermConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors for a radiotherm device."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [RadioThermRemoteTempSensor(coordinator)]
    if isinstance(coordinator.init_data.tstat, radiotherm.thermostat.CT80):
        entities.append(RadioThermHumiditySensor(coordinator))
    async_add_entities(entities)


class RadioThermRemoteTempSensor(RadioThermostatEntity, SensorEntity):
    """Sensor showing the remote temperature supplied to the thermostat."""

    _attr_translation_key = "remote_temp"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.FAHRENHEIT
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: RadioThermUpdateCoordinator) -> None:
        """Initialize the remote temp sensor."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.init_data.mac}_remote_temp"

    @callback
    @override
    def _process_data(self) -> None:
        """Update and validate the data from the thermostat."""
        self._attr_native_value = self.coordinator.remote_temp


class RadioThermHumiditySensor(RadioThermostatEntity, SensorEntity):
    """Sensor showing the local humidity reported by a CT80 thermostat."""

    _attr_translation_key = "humidity"
    _attr_device_class = SensorDeviceClass.HUMIDITY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: RadioThermUpdateCoordinator) -> None:
        """Initialize the humidity sensor."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.init_data.mac}_humidity"

    @callback
    @override
    def _process_data(self) -> None:
        """Update and validate the data from the thermostat."""
        self._attr_native_value = self.data.humidity
