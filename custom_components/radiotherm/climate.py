"""Support for Radio Thermostat wifi-enabled home thermostats."""

from typing import Any, override

from homeassistant.components.climate import (
    ATTR_TEMPERATURE,
    FAN_AUTO,
    FAN_OFF,
    FAN_ON,
    PRESET_AWAY,
    PRESET_HOME,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import PRECISION_HALVES, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    ATTR_BACKOFF,
    ATTR_FAN_ACTION,
    ATTR_HOLD,
    ATTR_OVERRIDE,
    ATTR_POLL_INTERVAL,
    ATTR_PROGRAM_MODE,
    CONF_HOLD_TEMP,
)
from .coordinator import RadioThermConfigEntry, RadioThermUpdateCoordinator
from .entity import RadioThermostatEntity

PRESET_HOLIDAY = "holiday"

PRESET_ALTERNATE = "alternate"

PRESET_DEFAULT = "default"

PRESET_HOLD = "hold"

STATE_CIRCULATE = "circulate"

PRESET_MODES = [
    PRESET_DEFAULT,
    PRESET_HOME,
    PRESET_ALTERNATE,
    PRESET_AWAY,
    PRESET_HOLIDAY,
    PRESET_HOLD,
]

OPERATION_LIST = [HVACMode.AUTO, HVACMode.COOL, HVACMode.HEAT, HVACMode.OFF]
CT30_FAN_OPERATION_LIST = [FAN_ON, FAN_AUTO]
CT80_FAN_OPERATION_LIST = [FAN_ON, STATE_CIRCULATE, FAN_AUTO]

# Mappings from radiotherm json data codes to and from Home Assistant state
# flags.  CODE is the thermostat integer code and these map to and
# from Home Assistant state flags.

# Programmed temperature mode of the thermostat.
CODE_TO_TEMP_MODE = {
    0: HVACMode.OFF,
    1: HVACMode.HEAT,
    2: HVACMode.COOL,
    3: HVACMode.AUTO,
}
TEMP_MODE_TO_CODE = {v: k for k, v in CODE_TO_TEMP_MODE.items()}

# Programmed fan mode (circulate is supported by CT80 models)
CODE_TO_FAN_MODE = {0: FAN_AUTO, 1: STATE_CIRCULATE, 2: FAN_ON}

FAN_MODE_TO_CODE = {v: k for k, v in CODE_TO_FAN_MODE.items()}

# Active thermostat state (is it heating or cooling?).  In the future
# this should probably made into heat and cool binary sensors.
CODE_TO_TEMP_STATE = {0: HVACAction.IDLE, 1: HVACAction.HEATING, 2: HVACAction.COOLING}

# Active fan state.  This is if the fan is actually on or not.  In the future
# this should probably made into a binary sensor for the fan.
CODE_TO_FAN_STATE = {0: FAN_OFF, 1: FAN_ON}

PRESET_MODE_TO_CODE = {
    PRESET_DEFAULT: -1,
    PRESET_HOME: 0,
    PRESET_ALTERNATE: 1,
    PRESET_AWAY: 2,
    PRESET_HOLIDAY: 3,
}

CODE_TO_PRESET_MODE = {v: k for k, v in PRESET_MODE_TO_CODE.items()}


PARALLEL_UPDATES = 1


def round_temp(temperature):
    """Round a temperature to the resolution of the thermostat.

    RadioThermostats can handle 0.5 degree temps so the input
    temperature is rounded to that value and returned.
    """
    return round(temperature * 2.0) / 2.0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RadioThermConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up climate for a radiotherm device."""
    async_add_entities([RadioThermostat(entry.runtime_data)])


class RadioThermostat(RadioThermostatEntity, ClimateEntity):
    """Representation of a Radio Thermostat."""

    _attr_hvac_modes = OPERATION_LIST
    _attr_native_temperature_unit = UnitOfTemperature.FAHRENHEIT
    _attr_precision = PRECISION_HALVES
    _attr_name = None

    def __init__(self, coordinator: RadioThermUpdateCoordinator) -> None:
        """Initialize the thermostat."""
        super().__init__(coordinator)
        self._attr_unique_id = self.init_data.mac
        self._attr_fan_modes = CT30_FAN_OPERATION_LIST
        self._attr_supported_features = (
            ClimateEntityFeature.TARGET_TEMPERATURE
            | ClimateEntityFeature.FAN_MODE
            | ClimateEntityFeature.TURN_OFF
            | ClimateEntityFeature.TURN_ON
        )
        if not self.init_data.is_ct80:
            return
        self._attr_fan_modes = CT80_FAN_OPERATION_LIST
        self._attr_supported_features |= ClimateEntityFeature.PRESET_MODE
        self._attr_preset_modes = PRESET_MODES

    @override
    async def async_set_fan_mode(self, fan_mode: str) -> None:
        """Turn fan on/off."""
        if (code := FAN_MODE_TO_CODE.get(fan_mode)) is None:
            raise ValueError(f"{fan_mode} is not a valid fan mode")
        await self.init_data.client.async_post_checked("tstat", {"fmode": code})
        self._attr_fan_mode = fan_mode
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

    @callback
    @override
    def _process_data(self) -> None:
        """Update and validate the data from the thermostat."""
        data = self.data.tstat
        if self.init_data.is_ct80:
            self._attr_current_humidity = self.data.humidity
            if data["hold"]:
                self._attr_preset_mode = PRESET_HOLD
            else:
                self._attr_preset_mode = CODE_TO_PRESET_MODE[data["program_mode"]]
        # Map thermostat values into various STATE_ flags.
        self._attr_native_current_temperature = data["temp"]
        self._attr_fan_mode = CODE_TO_FAN_MODE[data["fmode"]]
        self._attr_extra_state_attributes = {
            ATTR_FAN_ACTION: CODE_TO_FAN_STATE[data["fstate"]],
            ATTR_HOLD: bool(data["hold"]),
            ATTR_OVERRIDE: bool(data.get("override", 0)),
            ATTR_POLL_INTERVAL: round(
                self.coordinator.update_interval.total_seconds()
            ),
            ATTR_BACKOFF: self.coordinator.backoff_count,
        }
        if self.init_data.is_ct80:
            self._attr_extra_state_attributes[ATTR_PROGRAM_MODE] = data["program_mode"]
        self._attr_hvac_mode = CODE_TO_TEMP_MODE[data["tmode"]]
        if self.hvac_mode == HVACMode.OFF:
            self._attr_hvac_action = None
        else:
            self._attr_hvac_action = CODE_TO_TEMP_STATE[data["tstate"]]
        if self.hvac_mode == HVACMode.COOL:
            self._attr_native_target_temperature = data["t_cool"]
        elif self.hvac_mode == HVACMode.HEAT:
            self._attr_native_target_temperature = data["t_heat"]
        elif self.hvac_mode == HVACMode.AUTO:
            # This doesn't really work - tstate is only set if the HVAC is
            # active. If it's idle, we don't know what to do with the target
            # temperature.
            if self.hvac_action == HVACAction.COOLING:
                self._attr_native_target_temperature = data["t_cool"]
            elif self.hvac_action == HVACAction.HEATING:
                self._attr_native_target_temperature = data["t_heat"]

    @override
    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set new target temperature."""
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is None:
            return
        hold_temp = self.coordinator.config_entry.options.get(CONF_HOLD_TEMP, False)
        temperature = round_temp(temperature)
        client = self.init_data.client
        if self.hvac_mode == HVACMode.COOL:
            await client.async_post_checked("tstat", {"t_cool": temperature})
        elif self.hvac_mode == HVACMode.HEAT:
            await client.async_post_checked("tstat", {"t_heat": temperature})
        elif self.hvac_mode == HVACMode.AUTO:
            if self.hvac_action == HVACAction.COOLING:
                await client.async_post_checked("tstat", {"t_cool": temperature})
            elif self.hvac_action == HVACAction.HEATING:
                await client.async_post_checked("tstat", {"t_heat": temperature})
        if hold_temp:
            await client.async_post_checked("tstat", {"hold": 1})
        self._attr_native_target_temperature = temperature
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

    @override
    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set operation mode (auto, cool, heat, off)."""
        client = self.init_data.client
        if hvac_mode in (HVACMode.OFF, HVACMode.AUTO):
            await client.async_post_checked(
                "tstat", {"tmode": TEMP_MODE_TO_CODE[hvac_mode]}
            )
        # Setting t_cool or t_heat automatically changes tmode.
        elif hvac_mode == HVACMode.COOL:
            await client.async_post_checked(
                "tstat", {"t_cool": self.native_target_temperature}
            )
        elif hvac_mode == HVACMode.HEAT:
            await client.async_post_checked(
                "tstat", {"t_heat": self.native_target_temperature}
            )
        self._attr_hvac_mode = hvac_mode
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

    @override
    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set preset mode (Home, Alternate, Away, Holiday, Hold)."""
        if preset_mode not in PRESET_MODES:
            raise ValueError(f"{preset_mode} is not a valid preset_mode")
        client = self.init_data.client
        if preset_mode == PRESET_HOLD:
            await client.async_post_checked("tstat", {"hold": 1})
        else:
            # Selecting a program preset releases hold so the displayed
            # preset matches what the thermostat actually follows.
            await client.async_post_checked("tstat", {"hold": 0})
            await client.async_post_checked(
                "tstat", {"program_mode": PRESET_MODE_TO_CODE[preset_mode]}
            )
        self._attr_preset_mode = preset_mode
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()
