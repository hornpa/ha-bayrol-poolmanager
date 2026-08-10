"""Constants for the BAYROL PoolManager integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "bayrol_poolmanager"
PLATFORMS: Final = ["sensor", "binary_sensor", "select", "button"]

CONF_BACKWASH_CONTROL_ENABLED: Final = "backwash_control_enabled"
CONF_PUMP_ACCESS_CODE: Final = "pump_access_code"
CONF_PUMP_CONTROL_ENABLED: Final = "pump_control_enabled"
CONF_UNIT_ID: Final = "unit_id"
CONF_REDOX_ENABLED: Final = "redox_enabled"
CONF_SCAN_INTERVAL: Final = "scan_interval"
DEFAULT_HOST: Final = "poolmanager.local"
DEFAULT_PORT: Final = 502
DEFAULT_UNIT_ID: Final = 1
DEFAULT_REDOX_ENABLED: Final = True
DEFAULT_PUMP_CONTROL_ENABLED: Final = False
DEFAULT_BACKWASH_CONTROL_ENABLED: Final = False
# The PM5 Modbus server intermittently ignores a new TCP handshake when it
# follows a cleanly closed connection after only about 60 seconds. A small
# margin avoids that device-side cooldown while still sampling the observed
# two-minute backwash cycle at least once.
DEFAULT_SCAN_INTERVAL_SECONDS: Final = 75
MIN_SCAN_INTERVAL_SECONDS: Final = 75
MAX_SCAN_INTERVAL_SECONDS: Final = 3600
DEFAULT_TIMEOUT_SECONDS: Final = 5.0

XML_PATH: Final = "/cgi-bin/webgui.fcgi"
ALARM_XML_ITEM: Final = "1.1092"
CANISTER_XML_ITEMS: Final = {
    "ph_minus_canister_l": "44.2038",
    "chlorine_canister_l": "44.2013",
}

WUI_PUMP_MODE_KEY: Final = "60.5427.value"
WUI_PUMP_PAGE_COMMAND: Final = "1.1360.0"
WUI_BACKWASH_PAGE_COMMAND: Final = "1.1490.0"
WUI_BACKWASH_MODE_KEY: Final = "60.5836.value"
WUI_PUMP_STATUS_KEY: Final = "55.17106.status"
WUI_PUMP_ACTIVE_TEXT_KEY: Final = "55.17106.value"
WUI_BACKWASH_STATUS_KEY: Final = "55.17120.status"
WUI_BACKWASH_START_KEY: Final = "23.15084.0"
WUI_BACKWASH_START_VALUE: Final = "function"
BACKWASH_CONFIRM_ATTEMPTS: Final = 16
BACKWASH_CONFIRM_INTERVAL_SECONDS: Final = 10.0
WUI_TRANSPORT_RETRY_DELAY_SECONDS: Final = 1.5
PUMP_READBACK_ATTEMPTS: Final = 3
WUI_SCHEDULE_KEYS: Final = tuple(
    f"1.{address}.value" for address in range(1257, 1263)
)
WUI_READ_KEYS: Final = (
    WUI_PUMP_MODE_KEY,
    WUI_BACKWASH_MODE_KEY,
    WUI_PUMP_STATUS_KEY,
    WUI_PUMP_ACTIVE_TEXT_KEY,
    WUI_BACKWASH_STATUS_KEY,
    *WUI_SCHEDULE_KEYS,
)
WUI_PUMP_MODES: Final = {
    "1": "eco",
    "2": "normal",
    "4": "high",
    "8": "auto",
    "16": "off",
}
WUI_PUMP_MODE_VALUES: Final = {
    mode: raw_value for raw_value, mode in WUI_PUMP_MODES.items()
}
WUI_BACKWASH_MODES: Final = {
    "1": "auto",
    "2": "off",
}

# Key, Modbus function code, register, divisor.
MEASUREMENTS: Final = (
    ("ph", 4, 4001, 100.0),
    ("chlorine", 4, 4008, 100.0),
    ("redox", 4, 4022, 1.0),
    ("water_temperature", 4, 4033, 10.0),
    ("battery_voltage", 4, 4047, 100.0),
    ("ph_setpoint", 4, 3001, 100.0),
    ("chlorine_setpoint", 4, 3017, 100.0),
    ("redox_setpoint", 4, 3050, 1.0),
)

NO_FLOW_ALARM_IDS: Final = frozenset({2003, 2004})

# Alarm ID: (internal key, severity). "ignore" is an operating state.
ALARM_DEFINITIONS: Final = {
    2003: ("no_flow", "ignore"),
    2004: ("no_flow_in1", "ignore"),
    2005: ("ph_upper", "critical"),
    2006: ("ph_lower", "critical"),
    2009: ("ph_dosing", "critical"),
    2010: ("chlorine_upper", "critical"),
    2011: ("chlorine_lower", "critical"),
    2012: ("chlorine_level", "critical"),
    2013: ("chlorine_level_warning", "warning"),
    2014: ("chlorine_dosing", "critical"),
    2019: ("redox_upper", "critical"),
    2020: ("redox_lower", "critical"),
    2023: ("redox_dosing", "critical"),
    2034: ("battery", "warning"),
    2037: ("ph_level", "critical"),
    2038: ("ph_level_warning", "warning"),
}
