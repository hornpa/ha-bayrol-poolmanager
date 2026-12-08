"""Diagnostics for BAYROL PoolManager."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USERNAME,
)
from homeassistant.core import HomeAssistant

from .const import (
    CONF_BACKWASH_CONTROL_ENABLED,
    CONF_PUMP_ACCESS_CODE,
    CONF_PUMP_CONTROL_ENABLED,
    CONF_SCHEDULE_CONTROL_ENABLED,
    CONF_UNIT_ID,
    DEFAULT_BACKWASH_CONTROL_ENABLED,
    DEFAULT_PUMP_CONTROL_ENABLED,
    DEFAULT_SCHEDULE_CONTROL_ENABLED,
)
from .coordinator import BayrolCoordinator


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return non-secret diagnostic data."""
    control_enabled = entry.options.get(
        CONF_PUMP_CONTROL_ENABLED, DEFAULT_PUMP_CONTROL_ENABLED
    )
    backwash_control_enabled = entry.options.get(
        CONF_BACKWASH_CONTROL_ENABLED,
        DEFAULT_BACKWASH_CONTROL_ENABLED,
    )
    schedule_control_enabled = entry.options.get(
        CONF_SCHEDULE_CONTROL_ENABLED, DEFAULT_SCHEDULE_CONTROL_ENABLED
    )
    write_scope = []
    if schedule_control_enabled:
        write_scope.append("filter_and_backwash_timers")
    if control_enabled:
        write_scope.append("filter_pump_mode")
    if backwash_control_enabled:
        write_scope.append("backwash_start")
    result: dict[str, Any] = {
        "config": {
            # The address is local network detail and not needed for support.
            CONF_HOST: "**REDACTED**",
            CONF_PORT: entry.data[CONF_PORT],
            CONF_UNIT_ID: entry.data[CONF_UNIT_ID],
            "username_configured": bool(entry.data.get(CONF_USERNAME)),
            "password_configured": bool(entry.data.get(CONF_PASSWORD)),
            "pump_access_code_configured": bool(
                entry.data.get(CONF_PUMP_ACCESS_CODE)
            ),
            "options": dict(entry.options),
            "read_only": not (
                control_enabled
                or backwash_control_enabled
                or schedule_control_enabled
            ),
            "write_scope": write_scope,
        },
    }
    coordinator: BayrolCoordinator | None = getattr(
        entry, "runtime_data", None
    )
    if coordinator is None:
        result.update(
            {
                "reload_in_progress": True,
                "snapshot": None,
                "derived_history": None,
                "pump_command": {
                    "state": "unavailable",
                    "requested_mode": None,
                    "confirmed_mode": None,
                    "updated_at": None,
                    "error": None,
                },
                "backwash_command": {
                    "state": "unavailable",
                    "confirmed_running": None,
                    "updated_at": None,
                    "error": None,
                },
            }
        )
        return result

    snapshot = coordinator.data
    result.update(
        {
            "reload_in_progress": False,
            "snapshot": {
                "measurements": snapshot.measurements,
                "active_alarms": snapshot.active_alarms,
                "canisters": snapshot.canisters,
                "wui": (
                    {
                        "pump_mode": snapshot.wui.pump_mode,
                        "backwash_mode": snapshot.wui.backwash_mode,
                        "pump_running": snapshot.wui.pump_running,
                        "pump_operation": snapshot.wui.pump_operation,
                        "pump_active_text": snapshot.wui.pump_active_text,
                        "backwash_running": snapshot.wui.backwash_running,
                        "schedules": [
                            schedule.as_dict()
                            for schedule in snapshot.wui.schedules
                        ],
                    }
                    if snapshot.wui
                    else None
                ),
                "updated_at": snapshot.updated_at.isoformat(),
                "modbus_error": snapshot.modbus_error,
                "consecutive_modbus_failures": (
                    coordinator.consecutive_modbus_failures
                ),
                "xml_errors": snapshot.xml_errors,
                "wui_error": snapshot.wui_error,
            },
            "derived_history": coordinator.history.as_dict(),
            "pump_command": coordinator.pump_command.as_dict(),
            "backwash_command": coordinator.backwash_command.as_dict(),
        }
    )
    return result
