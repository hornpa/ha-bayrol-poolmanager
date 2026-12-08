"""Constants for the BAYROL PoolManager integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "bayrol_poolmanager"
PLATFORMS: Final = ["sensor", "binary_sensor", "select", "button"]

CONF_BACKWASH_CONTROL_ENABLED: Final = "backwash_control_enabled"
CONF_PUMP_ACCESS_CODE: Final = "pump_access_code"
CONF_PUMP_CONTROL_ENABLED: Final = "pump_control_enabled"
CONF_SCHEDULE_CONTROL_ENABLED: Final = "schedule_control_enabled"
CONF_UNIT_ID: Final = "unit_id"
CONF_REDOX_ENABLED: Final = "redox_enabled"
CONF_SCAN_INTERVAL: Final = "scan_interval"
DEFAULT_HOST: Final = "poolmanager.local"
DEFAULT_PORT: Final = 502
DEFAULT_UNIT_ID: Final = 1
DEFAULT_REDOX_ENABLED: Final = True
DEFAULT_PUMP_CONTROL_ENABLED: Final = False
DEFAULT_BACKWASH_CONTROL_ENABLED: Final = False
DEFAULT_SCHEDULE_CONTROL_ENABLED: Final = False
SERVICE_SET_FILTER_SCHEDULE: Final = "set_filter_schedule"
SERVICE_GET_BACKWASH_SCHEDULE: Final = "get_backwash_schedule"
SERVICE_SET_BACKWASH_SCHEDULE: Final = "set_backwash_schedule"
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
# A WUI session is reused across polls and renewed after this time.
WUI_SESSION_MAX_AGE_SECONDS: Final = 900.0
# The device clock (HH:MM) is requested with every read. It changes every
# minute, so an answer without it after this time is not a trustworthy
# "nothing changed" and the session is renewed.
WUI_CLOCK_KEY: Final = "40.0.now"
WUI_CLOCK_STALE_SECONDS: Final = 70.0
# Polls without usable alarm or WUI data after which the last known state is
# no longer shown as current.
STALE_AUXILIARY_POLLS: Final = 3
WUI_SCHEDULE_KEYS: Final = tuple(
    f"1.{address}.value" for address in range(1257, 1263)
)
# Detail fields of the six freely programmable timer intervals. The device
# numbers the time fields in two blocks of three, so they are listed
# explicitly instead of being derived from a base address.
WUI_SCHEDULE_OPERATION_ADDRESSES: Final = (5184, 5185, 5186, 5187, 5188, 5189)
WUI_SCHEDULE_WEEKDAY_ADDRESSES: Final = (5203, 5204, 5205, 5206, 5207, 5208)
WUI_SCHEDULE_START_ADDRESSES: Final = (8533, 8534, 8535, 8539, 8540, 8541)
WUI_SCHEDULE_END_ADDRESSES: Final = (8536, 8537, 8538, 8542, 8543, 8544)
SCHEDULE_FIELD_OPERATION: Final = "operation"
SCHEDULE_FIELD_WEEKDAYS: Final = "weekdays"
SCHEDULE_FIELD_START: Final = "start"
SCHEDULE_FIELD_END: Final = "end"


def _schedule_fields(position: int) -> dict[str, tuple[str, str]]:
    """Return field name -> (value key, editor page command)."""
    operation = WUI_SCHEDULE_OPERATION_ADDRESSES[position]
    weekdays = WUI_SCHEDULE_WEEKDAY_ADDRESSES[position]
    start = WUI_SCHEDULE_START_ADDRESSES[position]
    end = WUI_SCHEDULE_END_ADDRESSES[position]
    return {
        SCHEDULE_FIELD_OPERATION: (
            f"35.{operation}.value",
            f"26.{operation}.0",
        ),
        SCHEDULE_FIELD_WEEKDAYS: (
            f"36.{weekdays}.value",
            f"26.{weekdays}.0",
        ),
        SCHEDULE_FIELD_START: (f"40.{start}.value", f"27.{start}.0"),
        SCHEDULE_FIELD_END: (f"40.{end}.value", f"27.{end}.0"),
    }


# Interval index (1-6) -> field name -> (value key, editor page command).
WUI_SCHEDULE_FIELDS: Final = {
    position + 1: _schedule_fields(position) for position in range(6)
}
WUI_SCHEDULE_DETAIL_KEYS: Final = frozenset(
    value_key
    for fields in WUI_SCHEDULE_FIELDS.values()
    for value_key, _command in fields.values()
)
WUI_SCHEDULE_EDITOR_COMMANDS: Final = frozenset(
    command
    for fields in WUI_SCHEDULE_FIELDS.values()
    for _value_key, command in fields.values()
)
WUI_SCHEDULE_OPERATIONS: Final = {
    "1": "off",
    "2": "normal",
    "4": "eco",
    "8": "high",
}
WUI_SCHEDULE_OPERATION_VALUES: Final = {
    operation: raw_value
    for raw_value, operation in WUI_SCHEDULE_OPERATIONS.items()
}
# Bit 0 is Monday, bit 6 is Sunday. A mask of 0 switches the interval off.
SCHEDULE_WEEKDAYS: Final = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
SCHEDULE_READBACK_ATTEMPTS: Final = 3

# Timer of the automatic backwash. Its editor pages ask for the same access
# code as the pump page, but separately.
WUI_BACKWASH_TIMER_PAGE_COMMAND: Final = "1.1493.0"
BACKWASH_FIELD_CYCLE: Final = "cycle"
BACKWASH_FIELD_WEEKDAYS: Final = "weekdays"
BACKWASH_FIELD_START: Final = "start"
# Field name -> (value key, editor page command).
WUI_BACKWASH_SCHEDULE_FIELDS: Final = {
    BACKWASH_FIELD_CYCLE: ("35.5695.value", "26.5695.0"),
    BACKWASH_FIELD_WEEKDAYS: ("36.5694.value", "26.5694.0"),
    BACKWASH_FIELD_START: ("40.8653.value", "27.8653.0"),
}
WUI_BACKWASH_SCHEDULE_KEYS: Final = frozenset(
    value_key for value_key, _command in WUI_BACKWASH_SCHEDULE_FIELDS.values()
)
WUI_BACKWASH_SCHEDULE_EDITOR_COMMANDS: Final = frozenset(
    command for _value_key, command in WUI_BACKWASH_SCHEDULE_FIELDS.values()
)
WUI_BACKWASH_LAST_KEY: Final = "41.10007.value"
WUI_BACKWASH_NEXT_KEY: Final = "41.10005.value"
WUI_BACKWASH_CYCLES: Final = {
    "1": "weekly",
    "2": "every_2_weeks",
    "4": "every_3_weeks",
}
WUI_BACKWASH_CYCLE_VALUES: Final = {
    cycle: raw_value for raw_value, cycle in WUI_BACKWASH_CYCLES.items()
}
SCHEDULE_SESSION_ATTEMPTS: Final = 3
# Opening a session on the embedded web server regularly takes longer than
# the polling timeout, so the schedule action waits more patiently.
SCHEDULE_WUI_TIMEOUT_SECONDS: Final = 20.0
# After a dropped request the embedded web server refuses new connections
# for a few seconds.
SCHEDULE_SESSION_RETRY_DELAY_SECONDS: Final = 5.0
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

# Registers the device reports as signed 16-bit values.
SIGNED_MEASUREMENTS: Final = frozenset({"water_temperature", "redox"})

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
