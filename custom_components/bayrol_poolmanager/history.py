"""Local derived operating history for BAYROL PoolManager."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time
from typing import Any
from zoneinfo import ZoneInfo


def _parse_datetime(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


# Longest gap between two observations that still counts as observed time:
# two polls at the slowest allowed interval (3600 s) plus a margin.
MAX_CREDITED_GAP_SECONDS = 7800.0

@dataclass(slots=True)
class BayrolOperatingHistory:
    """Persistable history derived solely from confirmed local states."""

    runtime_date: str | None = None
    pump_runtime_seconds: float = 0.0
    observed_at: datetime | None = None
    pump_running: bool | None = None
    backwash_running: bool | None = None
    backwash_started_at: datetime | None = None
    last_backwash_at: datetime | None = None
    last_backwash_duration_seconds: float | None = None

    @classmethod
    def from_dict(cls, data: object) -> BayrolOperatingHistory:
        """Restore valid fields while safely ignoring corrupt state."""
        if not isinstance(data, dict):
            return cls()
        runtime = data.get("pump_runtime_seconds", 0.0)
        duration = data.get("last_backwash_duration_seconds")
        return cls(
            runtime_date=(
                data.get("runtime_date")
                if isinstance(data.get("runtime_date"), str)
                else None
            ),
            pump_runtime_seconds=(
                max(0.0, float(runtime))
                if isinstance(runtime, (int, float))
                else 0.0
            ),
            observed_at=_parse_datetime(data.get("observed_at")),
            pump_running=(
                data.get("pump_running")
                if isinstance(data.get("pump_running"), bool)
                else None
            ),
            backwash_running=(
                data.get("backwash_running")
                if isinstance(data.get("backwash_running"), bool)
                else None
            ),
            backwash_started_at=_parse_datetime(
                data.get("backwash_started_at")
            ),
            last_backwash_at=_parse_datetime(data.get("last_backwash_at")),
            last_backwash_duration_seconds=(
                max(0.0, float(duration))
                if isinstance(duration, (int, float))
                else None
            ),
        )

    def as_dict(self) -> dict[str, Any]:
        """Return JSON-serializable storage data."""
        return {
            "runtime_date": self.runtime_date,
            "pump_runtime_seconds": self.pump_runtime_seconds,
            "observed_at": (
                self.observed_at.isoformat() if self.observed_at else None
            ),
            "pump_running": self.pump_running,
            "backwash_running": self.backwash_running,
            "backwash_started_at": (
                self.backwash_started_at.isoformat()
                if self.backwash_started_at
                else None
            ),
            "last_backwash_at": (
                self.last_backwash_at.isoformat()
                if self.last_backwash_at
                else None
            ),
            "last_backwash_duration_seconds": (
                self.last_backwash_duration_seconds
            ),
        }

    def update(
        self,
        observed_at: datetime,
        pump_running: bool | None,
        backwash_running: bool | None,
        timezone: ZoneInfo,
    ) -> None:
        """Advance derived values to one newly confirmed WUI snapshot."""
        if observed_at.tzinfo is None:
            raise ValueError("Observed timestamp must be timezone-aware")
        now = observed_at.astimezone(UTC)
        today = now.astimezone(timezone).date()
        today_key = today.isoformat()
        midnight = datetime.combine(today, time.min, tzinfo=timezone)
        midnight_utc = midnight.astimezone(UTC)

        if self.runtime_date != today_key:
            self.runtime_date = today_key
            self.pump_runtime_seconds = 0.0

        if (
            self.observed_at is not None
            and self.pump_running is True
            and now > self.observed_at
        ):
            interval_start = max(self.observed_at, midnight_utc)
            # Without observations (restart, web interface down) nothing is
            # known about the pump, so long gaps are not credited.
            if now > interval_start and (
                now - self.observed_at
            ).total_seconds() <= MAX_CREDITED_GAP_SECONDS:
                self.pump_runtime_seconds += (
                    now - interval_start
                ).total_seconds()

        if backwash_running is True and self.backwash_started_at is None:
            self.backwash_started_at = now
        elif (
            backwash_running is False
            and self.backwash_started_at is not None
        ):
            self.last_backwash_at = self.backwash_started_at
            # The end is only known if it was observed without a long gap.
            if (
                self.observed_at is not None
                and (now - self.observed_at).total_seconds()
                <= MAX_CREDITED_GAP_SECONDS
            ):
                self.last_backwash_duration_seconds = max(
                    0.0, (now - self.backwash_started_at).total_seconds()
                )
            else:
                self.last_backwash_duration_seconds = None
            self.backwash_started_at = None

        self.observed_at = now
        self.pump_running = pump_running
        self.backwash_running = backwash_running

    def bootstrap(
        self,
        observed_at: datetime,
        pump_states: list[tuple[datetime, str]],
        backwash_states: list[tuple[datetime, str]],
        timezone: ZoneInfo,
    ) -> None:
        """Seed history once from existing local HA Recorder states."""
        now = observed_at.astimezone(UTC)
        today = now.astimezone(timezone).date()
        midnight = datetime.combine(today, time.min, tzinfo=timezone)
        midnight_utc = midnight.astimezone(UTC)
        self.runtime_date = today.isoformat()
        self.pump_runtime_seconds = _on_seconds_between(
            pump_states, midnight_utc, now
        )

        active_start: datetime | None = None
        for timestamp, state in sorted(backwash_states):
            timestamp = timestamp.astimezone(UTC)
            if timestamp > now:
                continue
            if state == "on":
                active_start = timestamp
            elif state == "off" and active_start is not None:
                self.last_backwash_at = active_start
                self.last_backwash_duration_seconds = max(
                    0.0, (timestamp - active_start).total_seconds()
                )
                active_start = None
        self.backwash_started_at = active_start


def _on_seconds_between(
    samples: list[tuple[datetime, str]],
    start: datetime,
    end: datetime,
) -> float:
    """Return time covered by ``on`` state samples in one interval."""
    state: str | None = None
    cursor = start
    total = 0.0
    for timestamp, sample_state in sorted(samples):
        timestamp = timestamp.astimezone(UTC)
        if timestamp <= start:
            state = sample_state
            continue
        if timestamp > end:
            break
        if state == "on":
            total += (timestamp - cursor).total_seconds()
        cursor = timestamp
        state = sample_state
    if state == "on" and end > cursor:
        total += (end - cursor).total_seconds()
    return max(0.0, total)
