"""Tests for locally derived PoolManager operating history."""

from __future__ import annotations

from datetime import UTC, datetime
import importlib.util
import sys
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

HISTORY_PATH = (
    Path(__file__).parents[1]
    / "custom_components"
    / "bayrol_poolmanager"
    / "history.py"
)
SPEC = importlib.util.spec_from_file_location("bayrol_history", HISTORY_PATH)
assert SPEC is not None and SPEC.loader is not None
history_module = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = history_module
SPEC.loader.exec_module(history_module)


class OperatingHistoryTest(unittest.TestCase):
    timezone = ZoneInfo("Europe/Berlin")

    def test_long_gap_without_observations_is_not_credited(self) -> None:
        state = history_module.BayrolOperatingHistory()
        # Running at 01:00, then nothing is observed for nine hours
        # (restart, web interface down). Only what follows counts.
        state.update(
            datetime(2026, 7, 30, 1, 0, tzinfo=UTC), True, True, self.timezone
        )
        state.update(
            datetime(2026, 7, 30, 10, 0, tzinfo=UTC), True, False, self.timezone
        )
        self.assertEqual(state.pump_runtime_seconds, 0)
        self.assertIsNone(state.last_backwash_duration_seconds)
        state.update(
            datetime(2026, 7, 30, 10, 5, tzinfo=UTC), True, False, self.timezone
        )
        self.assertEqual(state.pump_runtime_seconds, 300)

    def test_accumulates_only_confirmed_running_intervals(self) -> None:
        state = history_module.BayrolOperatingHistory()
        state.update(
            datetime(2026, 7, 30, 6, 0, tzinfo=UTC),
            True,
            False,
            self.timezone,
        )
        state.update(
            datetime(2026, 7, 30, 7, 0, tzinfo=UTC),
            False,
            False,
            self.timezone,
        )
        state.update(
            datetime(2026, 7, 30, 8, 0, tzinfo=UTC),
            False,
            False,
            self.timezone,
        )
        self.assertEqual(state.runtime_date, "2026-07-30")
        self.assertEqual(state.pump_runtime_seconds, 3600)

    def test_unknown_state_does_not_extend_runtime(self) -> None:
        state = history_module.BayrolOperatingHistory()
        state.update(
            datetime(2026, 7, 30, 6, 0, tzinfo=UTC),
            True,
            False,
            self.timezone,
        )
        state.update(
            datetime(2026, 7, 30, 6, 5, tzinfo=UTC),
            None,
            False,
            self.timezone,
        )
        state.update(
            datetime(2026, 7, 30, 7, 0, tzinfo=UTC),
            True,
            False,
            self.timezone,
        )
        self.assertEqual(state.pump_runtime_seconds, 300)

    def test_resets_at_local_midnight(self) -> None:
        state = history_module.BayrolOperatingHistory()
        state.update(
            datetime(2026, 7, 30, 21, 59, tzinfo=UTC),
            True,
            False,
            self.timezone,
        )
        state.update(
            datetime(2026, 7, 30, 22, 1, tzinfo=UTC),
            True,
            False,
            self.timezone,
        )
        self.assertEqual(state.runtime_date, "2026-07-31")
        self.assertEqual(state.pump_runtime_seconds, 60)

    def test_records_backwash_start_and_duration(self) -> None:
        state = history_module.BayrolOperatingHistory()
        started = datetime(2026, 7, 30, 13, 4, 35, tzinfo=UTC)
        state.update(started, True, True, self.timezone)
        state.update(
            datetime(2026, 7, 30, 13, 6, 40, tzinfo=UTC),
            True,
            False,
            self.timezone,
        )
        self.assertEqual(state.last_backwash_at, started)
        self.assertEqual(state.last_backwash_duration_seconds, 125)
        self.assertIsNone(state.backwash_started_at)

    def test_round_trips_persisted_history(self) -> None:
        state = history_module.BayrolOperatingHistory()
        state.update(
            datetime(2026, 7, 30, 13, 0, tzinfo=UTC),
            True,
            True,
            self.timezone,
        )
        restored = history_module.BayrolOperatingHistory.from_dict(
            state.as_dict()
        )
        self.assertEqual(restored.as_dict(), state.as_dict())

    def test_bootstraps_today_and_last_backwash_from_recorder(self) -> None:
        state = history_module.BayrolOperatingHistory()
        now = datetime(2026, 7, 30, 18, 0, tzinfo=UTC)
        state.bootstrap(
            now,
            [
                (datetime(2026, 7, 30, 5, 0, tzinfo=UTC), "off"),
                (datetime(2026, 7, 30, 6, 0, tzinfo=UTC), "on"),
                (datetime(2026, 7, 30, 17, 0, tzinfo=UTC), "off"),
            ],
            [
                (datetime(2026, 7, 30, 13, 4, 35, tzinfo=UTC), "on"),
                (datetime(2026, 7, 30, 13, 6, 40, tzinfo=UTC), "off"),
            ],
            self.timezone,
        )
        self.assertEqual(state.pump_runtime_seconds, 11 * 3600)
        self.assertEqual(
            state.last_backwash_at,
            datetime(2026, 7, 30, 13, 4, 35, tzinfo=UTC),
        )
        self.assertEqual(state.last_backwash_duration_seconds, 125)

    def test_ignores_corrupt_persisted_values(self) -> None:
        restored = history_module.BayrolOperatingHistory.from_dict(
            {
                "pump_runtime_seconds": "not-a-number",
                "observed_at": "not-a-date",
                "pump_running": "yes",
            }
        )
        self.assertEqual(restored.pump_runtime_seconds, 0)
        self.assertIsNone(restored.observed_at)
        self.assertIsNone(restored.pump_running)
