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
from homeassistant.helpers.entity import EntityCategory

from .const import COOL, HEAT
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
    entities: list[SensorEntity] = [
        RadioThermRemoteTempSensor(coordinator),
        RadioThermProgramSensor(coordinator, HEAT),
        RadioThermProgramSensor(coordinator, COOL),
        RadioThermSettingsSensor(coordinator),
    ]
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


class RadioThermProgramSensor(RadioThermostatEntity, SensorEntity):
    """Sensor showing the stored program last read from the thermostat."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: RadioThermUpdateCoordinator, mode: str) -> None:
        """Initialize the program sensor."""
        self._mode = mode
        self._attr_unique_id = f"{coordinator.init_data.mac}_program_{mode}"
        self._attr_translation_key = f"program_{mode}"
        super().__init__(coordinator)

    @callback
    @override
    def _process_data(self) -> None:
        """Update and validate the data from the thermostat."""
        program = self.coordinator.program.get(self._mode)
        if program is None:
            self._attr_native_value = None
            self._attr_extra_state_attributes = {}
            return
        self._attr_native_value = program["fetched_at"]
        self._attr_extra_state_attributes = {"program": program["week"]}


class RadioThermSettingsSensor(RadioThermostatEntity, SensorEntity):
    """Sensor showing the settings last read from the thermostat."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "settings"
    _attr_icon = "mdi:cog"

    def __init__(self, coordinator: RadioThermUpdateCoordinator) -> None:
        """Initialize the settings sensor."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.init_data.mac}_settings"

    @callback
    @override
    def _process_data(self) -> None:
        """Update and validate the data from the thermostat."""
        settings = self.coordinator.settings
        if not settings:
            self._attr_native_value = None
            self._attr_extra_state_attributes = {}
            return
        self._attr_native_value = settings["fetched_at"]
        self._attr_extra_state_attributes = {"settings": settings["settings"]}
