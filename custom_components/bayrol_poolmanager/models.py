"""Data models for the BAYROL PoolManager integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .const import ALARM_DEFINITIONS, NO_FLOW_ALARM_IDS


@dataclass(frozen=True, slots=True)
class ScheduleInterval:
    """One normalized read-only filter-pump schedule interval."""

    index: int
    enabled: bool | None
    weekdays: str | None
    start: str | None
    end: str | None
    operation: str | None
    raw: str

    def as_dict(self) -> dict[str, int | bool | str | None]:
        """Return a Home Assistant state-attribute-safe representation."""
        return {
            "index": self.index,
            "enabled": self.enabled,
            "weekdays": self.weekdays,
            "start": self.start,
            "end": self.end,
            "operation": self.operation,
            "raw": self.raw,
        }


@dataclass(frozen=True, slots=True)
class WuiSnapshot:
    """Read-only values from the authenticated local WUI."""

    pump_mode: str
    backwash_mode: str
    pump_running: bool | None
    pump_operation: str
    pump_active_text: str
    backwash_running: bool | None
    schedules: tuple[ScheduleInterval, ...]

    @property
    def active_schedule_count(self) -> int:
        """Return the number of intervals not reported as switched off."""
        return sum(schedule.enabled is True for schedule in self.schedules)


@dataclass(frozen=True, slots=True)
class PumpCommandStatus:
    """Last explicitly requested filter-pump mode operation."""

    state: str = "idle"
    requested_mode: str | None = None
    confirmed_mode: str | None = None
    updated_at: datetime | None = None
    error: str | None = None

    def as_dict(self) -> dict[str, str | None]:
        """Return a diagnostics-safe representation."""
        return {
            "state": self.state,
            "requested_mode": self.requested_mode,
            "confirmed_mode": self.confirmed_mode,
            "updated_at": (
                self.updated_at.isoformat() if self.updated_at else None
            ),
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class BackwashCommandStatus:
    """Last explicitly requested backwash start operation."""

    state: str = "idle"
    confirmed_running: bool | None = None
    updated_at: datetime | None = None
    error: str | None = None

    def as_dict(self) -> dict[str, str | bool | None]:
        """Return a diagnostics-safe representation."""
        return {
            "state": self.state,
            "confirmed_running": self.confirmed_running,
            "updated_at": (
                self.updated_at.isoformat() if self.updated_at else None
            ),
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class BayrolSnapshot:
    """One consistent read-only snapshot of the PoolManager."""

    measurements: dict[str, float]
    active_alarms: dict[int, str] | None
    canisters: dict[str, float | None]
    wui: WuiSnapshot | None
    updated_at: datetime
    modbus_error: bool = False
    xml_errors: tuple[str, ...] = field(default_factory=tuple)
    wui_error: bool = False

    @property
    def no_flow(self) -> bool | None:
        """Return flow state, or None when alarm state is unavailable."""
        if self.active_alarms is None:
            return None
        return bool(NO_FLOW_ALARM_IDS.intersection(self.active_alarms))

    @property
    def critical_alarm_ids(self) -> set[int] | None:
        """Return active critical alarm IDs."""
        if self.active_alarms is None:
            return None
        return {
            alarm_id
            for alarm_id in self.active_alarms
            if ALARM_DEFINITIONS.get(alarm_id, ("unknown", "warning"))[1]
            == "critical"
        }

    @property
    def warning_alarm_ids(self) -> set[int] | None:
        """Return active warning alarm IDs, including unknown alarms."""
        if self.active_alarms is None:
            return None
        return {
            alarm_id
            for alarm_id in self.active_alarms
            if ALARM_DEFINITIONS.get(alarm_id, ("unknown", "warning"))[1]
            == "warning"
        }

    @property
    def actionable_alarm_ids(self) -> set[int] | None:
        """Return all active alarms except known operating states."""
        critical = self.critical_alarm_ids
        warning = self.warning_alarm_ids
        if critical is None or warning is None:
            return None
        return critical | warning

    @property
    def alarm_severity(self) -> str | None:
        """Return the aggregate alarm severity."""
        critical = self.critical_alarm_ids
        warning = self.warning_alarm_ids
        if critical is None or warning is None:
            return None
        if critical:
            return "critical"
        if warning:
            return "warning"
        return "ok"
