"""Constants for the Radio Thermostat integration."""

DOMAIN = "radiotherm"

TIMEOUT = 25

# Options
CONF_HOLD_TEMP = "hold_temp"

# Services
SERVICE_SYNC_TIME = "sync_time"
SERVICE_SET_REMOTE_TEMP = "set_remote_temp"
SERVICE_CLEAR_REMOTE_TEMP = "clear_remote_temp"
SERVICE_SET_TEMPORARY_TEMPERATURE = "set_temporary_temperature"
SERVICE_SET_PROGRAM = "set_program"
SERVICE_GET_PROGRAM = "get_program"
SERVICE_GET_SETTINGS = "get_settings"
SERVICE_RAW_REQUEST = "raw_request"

ATTR_FAN_ACTION = "fan_action"
ATTR_OVERRIDE = "override"
ATTR_PROGRAM_MODE = "program_mode"
ATTR_REMOTE_TEMP = "remote_temp"
ATTR_HOLD = "hold"
ATTR_POLL_INTERVAL = "polling_interval"
ATTR_BACKOFF = "polling_backoff"
ATTR_MODE = "mode"
ATTR_DAY = "day"
ATTR_PERIODS = "periods"
ATTR_HOUR = "hour"
ATTR_MINUTE = "minute"
ATTR_TEMP = "temp"
ATTR_METHOD = "method"
ATTR_PATH = "path"
ATTR_PAYLOAD = "payload"

EVENT_RAW_RESPONSE = "radiotherm_raw_response"
EVENT_PROGRAM = "radiotherm_program"
EVENT_SETTINGS = "radiotherm_settings"

SETTINGS_ENDPOINTS = {
    "hvac_settings": "tstat/hvac_settings",
    "sys": "sys",
    "network": "sys/network",
    "mode": "sys/mode",
    "led": "tstat/led",
    "power": "tstat/power",
    "cloud": "cloud",
}

HEAT = "heat"
COOL = "cool"

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

MAX_PERIODS = 4
MAX_RESPONSE_BYTES = 65536

REQUEST_PACE = 0.3
STARTED_WAIT_TIMEOUT = 600
WRITE_VERIFY_DELAY = 1.5
DAY_READ_ATTEMPTS = 3

IMPORT_DELAY = 60
