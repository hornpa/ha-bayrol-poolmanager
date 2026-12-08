"""Tests for the read-only API normalization and safety contract."""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

COMPONENT = (
    Path(__file__).parents[1]
    / "custom_components"
    / "bayrol_poolmanager"
)
PACKAGE = "bayrol_api_test"
package = types.ModuleType(PACKAGE)
package.__path__ = [str(COMPONENT)]
sys.modules[PACKAGE] = package

if "aiohttp" not in sys.modules:
    aiohttp = types.ModuleType("aiohttp")
    aiohttp.ClientError = type("ClientError", (Exception,), {})
    aiohttp.ClientSession = object
    sys.modules["aiohttp"] = aiohttp


def _load(name: str):
    path = COMPONENT / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"{PACKAGE}.{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


const = _load("const")
_load("models")
_load("parser")
api_module = _load("api")


def _wui_values() -> dict[str, str]:
    values = {
        const.WUI_PUMP_MODE_KEY: "8",
        const.WUI_BACKWASH_MODE_KEY: "1",
        const.WUI_PUMP_STATUS_KEY: "0",
        const.WUI_PUMP_ACTIVE_TEXT_KEY: (
            "Filterpumpe (Normal-Betrieb)"
        ),
        const.WUI_BACKWASH_STATUS_KEY: "1",
    }
    values.update(
        {
            key: (
                "Zeitintervall 1 (Montag - Sonntag, 08:00-21:00, "
                "Normal-Betrieb)"
                if index == 1
                else f"Zeitintervall {index} (Aus)"
            )
            for index, key in enumerate(
                const.WUI_SCHEDULE_KEYS, start=1
            )
        }
    )
    return values


class ApiNormalizationTest(unittest.TestCase):
    def test_builds_normalized_wui_snapshot(self) -> None:
        snapshot = api_module.BayrolApi._parse_wui_snapshot(_wui_values())
        self.assertEqual(snapshot.pump_mode, "auto")
        self.assertEqual(snapshot.pump_operation, "normal")
        self.assertIs(snapshot.pump_running, True)
        self.assertIs(snapshot.backwash_running, False)
        self.assertEqual(snapshot.active_schedule_count, 1)
        self.assertEqual(snapshot.schedules[0].start, "08:00")

    def test_rejects_unknown_wui_enum(self) -> None:
        values = _wui_values()
        values[const.WUI_PUMP_MODE_KEY] = "999"
        with self.assertRaises(api_module.BayrolProtocolError):
            api_module.BayrolApi._parse_wui_snapshot(values)


class ApiReadOnlyContractTest(unittest.IsolatedAsyncioTestCase):
    async def test_rejects_device_write_payload(self) -> None:
        api = api_module.BayrolApi(object(), "pool.local", 502, 1)
        api._wui_sid = "test-session"
        with self.assertRaisesRegex(ValueError, "outside the allowlist"):
            await api._async_wui_post(
                {"set": {const.WUI_PUMP_MODE_KEY: "16"}}
            )

    async def test_rejects_read_outside_allowlist(self) -> None:
        api = api_module.BayrolApi(object(), "pool.local", 502, 1)
        with self.assertRaisesRegex(ValueError, "read allowlist"):
            await api._async_wui_get(("23.15084.0",))

    async def test_retries_one_transient_wui_read_connection(self) -> None:
        api = api_module.BayrolApi(object(), "pool.local", 502, 1)
        api._wui_sid = "first-session"
        api._async_wui_post = AsyncMock(
            side_effect=[
                api_module.BayrolConnectionError("timeout"),
                {
                    "data": {
                        const.WUI_PUMP_MODE_KEY: "8",
                        const.WUI_CLOCK_KEY: "10:00",
                    }
                },
            ]
        )

        async def fake_login() -> None:
            api._wui_sid = "second-session"

        api._async_wui_login = AsyncMock(side_effect=fake_login)
        original_sleep = api_module.asyncio.sleep
        api_module.asyncio.sleep = AsyncMock()
        try:
            values = await api._async_wui_get_locked(
                (const.WUI_PUMP_MODE_KEY,)
            )
        finally:
            api_module.asyncio.sleep = original_sleep

        self.assertEqual(values[const.WUI_PUMP_MODE_KEY], "8")
        self.assertEqual(api._async_wui_post.await_count, 2)
        api._async_wui_login.assert_awaited_once()

    async def test_unchanged_values_are_served_without_a_new_login(
        self,
    ) -> None:
        api = api_module.BayrolApi(object(), "pool.local", 502, 1)
        api._wui_sid = "one-session"
        api._async_wui_login = AsyncMock()
        # The device reports a value once and then only when it changes.
        api._async_wui_post = AsyncMock(
            side_effect=[
                {
                    "data": {
                        const.WUI_PUMP_MODE_KEY: "8",
                        const.WUI_CLOCK_KEY: "10:00",
                    }
                },
                {"data": {}},
                {"data": {const.WUI_PUMP_MODE_KEY: "2"}},
                {},
            ]
        )

        seen = [
            (await api._async_wui_get_locked((const.WUI_PUMP_MODE_KEY,)))[
                const.WUI_PUMP_MODE_KEY
            ]
            for _ in range(4)
        ]

        self.assertEqual(seen, ["8", "8", "2", "2"])
        api._async_wui_login.assert_not_awaited()
        self.assertEqual(api._wui_sid, "one-session")

    async def test_new_session_never_reuses_old_values(self) -> None:
        api = api_module.BayrolApi(object(), "pool.local", 502, 1)
        api._wui_sid = "first-session"
        api._async_wui_post = AsyncMock(
            side_effect=[
                {
                    "data": {
                        const.WUI_PUMP_MODE_KEY: "8",
                        const.WUI_CLOCK_KEY: "10:00",
                    }
                },
                {"data": {}},
                {
                    "data": {
                        const.WUI_PUMP_MODE_KEY: "16",
                        const.WUI_CLOCK_KEY: "10:01",
                    }
                },
            ]
        )

        async def fake_login() -> None:
            api._wui_sid = "second-session"

        api._async_wui_login = AsyncMock(side_effect=fake_login)
        await api._async_wui_get_locked((const.WUI_PUMP_MODE_KEY,))
        api._wui_sid = None  # e.g. dropped by a failed request elsewhere

        # The fresh session answers with nothing first: that must not be
        # filled from the previous session but lead to one more login.
        values = await api._async_wui_get_locked((const.WUI_PUMP_MODE_KEY,))

        self.assertEqual(values[const.WUI_PUMP_MODE_KEY], "16")
        self.assertEqual(api._async_wui_login.await_count, 2)

    async def test_session_is_renewed_after_bounded_age(self) -> None:
        api = api_module.BayrolApi(object(), "pool.local", 502, 1)
        api._wui_sid = "old-session"
        api._async_wui_post = AsyncMock(
            return_value={
                "data": {
                    const.WUI_PUMP_MODE_KEY: "8",
                    const.WUI_CLOCK_KEY: "10:00",
                }
            }
        )

        async def fake_login() -> None:
            api._wui_sid = "new-session"

        api._async_wui_login = AsyncMock(side_effect=fake_login)
        await api._async_wui_get_locked((const.WUI_PUMP_MODE_KEY,))
        api._async_wui_login.assert_not_awaited()

        api._wui_cache_since -= const.WUI_SESSION_MAX_AGE_SECONDS + 1
        await api._async_wui_get_locked((const.WUI_PUMP_MODE_KEY,))

        api._async_wui_login.assert_awaited_once()
        self.assertEqual(api._wui_sid, "new-session")

    async def test_answer_without_clock_is_not_trusted_after_a_minute(
        self,
    ) -> None:
        api = api_module.BayrolApi(object(), "pool.local", 502, 1)
        api._wui_sid = "quiet-session"
        fresh = {
            "data": {
                const.WUI_PUMP_MODE_KEY: "16",
                const.WUI_CLOCK_KEY: "10:02",
            }
        }
        api._async_wui_post = AsyncMock(
            side_effect=[
                {
                    "data": {
                        const.WUI_PUMP_MODE_KEY: "8",
                        const.WUI_CLOCK_KEY: "10:00",
                    }
                },
                {"data": {}},
                fresh,
            ]
        )

        async def fake_login() -> None:
            api._wui_sid = "renewed-session"

        api._async_wui_login = AsyncMock(side_effect=fake_login)
        await api._async_wui_get_locked((const.WUI_PUMP_MODE_KEY,))
        # More than a minute later the clock must have changed. An empty
        # answer is then a dead session, not "nothing changed".
        api._wui_clock_seen -= const.WUI_CLOCK_STALE_SECONDS + 1

        values = await api._async_wui_get_locked((const.WUI_PUMP_MODE_KEY,))

        self.assertEqual(values[const.WUI_PUMP_MODE_KEY], "16")
        api._async_wui_login.assert_awaited_once()
        self.assertEqual(
            api._async_wui_post.await_args_list[0].args[0],
            {"get": [const.WUI_PUMP_MODE_KEY, const.WUI_CLOCK_KEY]},
        )

    async def test_device_without_clock_falls_back_to_session_age(
        self,
    ) -> None:
        api = api_module.BayrolApi(object(), "pool.local", 502, 1)
        api._wui_sid = "no-clock-session"
        api._async_wui_login = AsyncMock()
        api._async_wui_post = AsyncMock(
            side_effect=[
                {"data": {const.WUI_PUMP_MODE_KEY: "8"}},
                {"data": {}},
            ]
        )
        first = await api._async_wui_get_locked((const.WUI_PUMP_MODE_KEY,))
        second = await api._async_wui_get_locked((const.WUI_PUMP_MODE_KEY,))
        self.assertEqual(first, second)
        self.assertFalse(api._wui_clock_supported)
        api._async_wui_login.assert_not_awaited()

    async def test_rejects_malformed_payload_shapes(self) -> None:
        api = api_module.BayrolApi(
            object(),
            "pool.local",
            502,
            1,
            pump_control_enabled=True,
            pump_access_code="test-code",
        )
        api._wui_sid = "test-session"
        for payload in (
            {"get": [["60.5427.value"]]},
            {"get": [1]},
            {"set": {1: "test-code"}},
            {"set": {"42.\u0663.code": "test-code"}},
            {"set": {"42.\u00b2.code": "test-code"}},
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    await api._async_wui_post(payload)

    async def test_snapshot_does_not_queue_behind_a_running_action(
        self,
    ) -> None:
        api = api_module.BayrolApi(
            object(),
            "pool.local",
            502,
            1,
            username="local-user",
            password="local-password",
        )
        api._async_read_registers = AsyncMock(return_value={"ph": 7.2})
        api._async_fetch_xml = AsyncMock(
            side_effect=api_module.BayrolConnectionError("down")
        )
        api._async_wui_get = AsyncMock()

        async with api._wui_lock:
            snapshot = await asyncio.wait_for(
                api.async_fetch_snapshot(), timeout=2
            )

        api._async_wui_get.assert_not_awaited()
        self.assertIsNone(snapshot.wui)
        self.assertFalse(snapshot.wui_error)

    def test_wui_timeout_override_leaves_polling_timeout_alone(self) -> None:
        api = api_module.BayrolApi(object(), "pool.local", 502, 1, timeout=5.0)
        self.assertEqual(api._wui_timeout, 5.0)
        api._wui_timeout_override = 20.0
        self.assertEqual(api._wui_timeout, 20.0)
        self.assertEqual(api.timeout, 5.0)

    async def test_modbus_outage_keeps_alarms_and_web_interface(self) -> None:
        api = api_module.BayrolApi(
            object(),
            "pool.local",
            502,
            1,
            username="local-user",
            password="local-password",
        )
        api._async_read_registers = AsyncMock(side_effect=OSError("down"))
        api._async_fetch_xml = AsyncMock(
            side_effect=api_module.BayrolConnectionError("down")
        )
        api._async_wui_get = AsyncMock(return_value=_wui_values())

        snapshot = await api.async_fetch_snapshot()

        self.assertTrue(snapshot.modbus_error)
        self.assertEqual(snapshot.measurements, {})
        self.assertIsNotNone(snapshot.wui)
        self.assertIsNone(snapshot.active_alarms)

    async def test_total_outage_is_a_connection_error(self) -> None:
        api = api_module.BayrolApi(
            object(),
            "pool.local",
            502,
            1,
            username="local-user",
            password="local-password",
        )
        api._async_read_registers = AsyncMock(side_effect=OSError("down"))
        api._async_fetch_xml = AsyncMock(
            side_effect=api_module.BayrolConnectionError("down")
        )
        api._async_wui_get = AsyncMock(
            side_effect=api_module.BayrolConnectionError("down")
        )
        with self.assertRaises(api_module.BayrolConnectionError):
            await api.async_fetch_snapshot()

    async def test_signed_registers_are_read_as_negative_values(self) -> None:
        api = api_module.BayrolApi(object(), "pool.local", 502, 1)
        raw_values = {4033: 0xFFF6, 4022: 0xFF9C, 4001: 720}  # -10, -100

        class Reader:
            def __init__(self) -> None:
                self.pending = b""

            async def readexactly(self, count: int) -> bytes:
                chunk, self.pending = self.pending[:count], self.pending[count:]
                return chunk

        class Writer:
            def __init__(self, reader: Reader) -> None:
                self.reader = reader

            def write(self, request: bytes) -> None:
                transaction = request[0:2]
                unit, function = request[6], request[7]
                address = int.from_bytes(request[8:10], "big")
                value = raw_values[address].to_bytes(2, "big")
                pdu = bytes([function, 2]) + value
                self.reader.pending = (
                    transaction
                    + b"\x00\x00"
                    + (len(pdu) + 1).to_bytes(2, "big")
                    + bytes([unit])
                    + pdu
                )

            async def drain(self) -> None:
                return None

            def close(self) -> None:
                return None

            async def wait_closed(self) -> None:
                return None

        async def open_connection(host, port):
            reader = Reader()
            return reader, Writer(reader)

        original = api_module.asyncio.open_connection
        api_module.asyncio.open_connection = open_connection
        try:
            values = await api._async_read_registers(
                (
                    ("water_temperature", 4, 4033, 10.0),
                    ("redox", 4, 4022, 1.0),
                    ("ph", 4, 4001, 100.0),
                )
            )
        finally:
            api_module.asyncio.open_connection = original

        self.assertEqual(
            values, {"water_temperature": -1.0, "redox": -100.0, "ph": 7.2}
        )

    async def test_redox_option_removes_redox_modbus_reads(self) -> None:
        api = api_module.BayrolApi(
            object(), "pool.local", 502, 1, redox_enabled=False
        )
        api._async_read_registers = AsyncMock(
            return_value={"ph": 7.2}
        )
        api._async_fetch_xml = AsyncMock(
            side_effect=[
                b"<root/>",
                b'<item label="Niveau (5,0 l)"/>',
                b'<item label="Niveau (5,0 l)"/>',
            ]
        )
        snapshot = await api.async_fetch_snapshot()
        definitions = api._async_read_registers.await_args.args[0]
        self.assertNotIn("redox", {item[0] for item in definitions})
        self.assertNotIn(
            "redox_setpoint", {item[0] for item in definitions}
        )
        self.assertEqual(snapshot.measurements, {"ph": 7.2})


class PumpModeWriteContractTest(unittest.IsolatedAsyncioTestCase):
    def _control_api(self) -> object:
        api = api_module.BayrolApi(
            object(),
            "pool.local",
            502,
            1,
            username="local-user",
            password="local-password",
            pump_control_enabled=True,
            pump_access_code="test-code",
        )
        return api

    async def test_rejects_unknown_mode_before_network_access(self) -> None:
        api = self._control_api()
        api._async_wui_post = AsyncMock()
        with self.assertRaisesRegex(ValueError, "unknown filter-pump"):
            await api.async_set_pump_mode("turbo")
        api._async_wui_post.assert_not_awaited()

    async def test_requires_explicit_control_opt_in(self) -> None:
        api = api_module.BayrolApi(object(), "pool.local", 502, 1)
        with self.assertRaisesRegex(
            api_module.BayrolWriteError, "disabled"
        ):
            await api.async_set_pump_mode("auto")

    async def test_rejects_all_other_device_set_fields(self) -> None:
        api = self._control_api()
        api._wui_sid = "test-session"
        for payload in (
            {"set": {"23.15084.0": "function"}},
            {"set": {"60.5836.value": "2"}},
            {"set": {"34.3001.value": "7.4"}},
            {"set": {"43.9173.code": "test-code"}},
        ):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(ValueError, "allowlist"):
                    await api._async_wui_post(payload)

    async def test_pump_set_requires_access_grant(self) -> None:
        api = self._control_api()
        api._wui_sid = "test-session"
        with self.assertRaisesRegex(ValueError, "allowlist"):
            await api._async_wui_post(
                {"set": {const.WUI_PUMP_MODE_KEY: "8"}}
            )

    async def test_writes_one_allowlisted_value_and_confirms_readback(
        self,
    ) -> None:
        api = self._control_api()
        api._async_wui_get_locked = AsyncMock(
            side_effect=[
                {const.WUI_PUMP_MODE_KEY: "8"},
                {const.WUI_PUMP_MODE_KEY: "2"},
            ]
        )
        api._async_ensure_pump_access_locked = AsyncMock()
        api._async_wui_post = AsyncMock(return_value={"event": {"type": 0}})

        confirmed = await api.async_set_pump_mode("normal")

        self.assertEqual(confirmed, "normal")
        api._async_wui_post.assert_awaited_once_with(
            {"set": {const.WUI_PUMP_MODE_KEY: "2"}}
        )
        self.assertEqual(api._async_wui_get_locked.await_count, 2)

    async def test_never_retries_an_unacknowledged_write(self) -> None:
        api = self._control_api()
        api._async_wui_get_locked = AsyncMock(
            return_value={const.WUI_PUMP_MODE_KEY: "8"}
        )
        api._async_ensure_pump_access_locked = AsyncMock()
        api._async_wui_post = AsyncMock(
            side_effect=api_module.BayrolConnectionError("timeout")
        )

        original_sleep = api_module.asyncio.sleep
        api_module.asyncio.sleep = AsyncMock()
        try:
            with self.assertRaises(api_module.BayrolWriteError):
                await api.async_set_pump_mode("off")
        finally:
            api_module.asyncio.sleep = original_sleep

        api._async_wui_post.assert_awaited_once_with(
            {"set": {const.WUI_PUMP_MODE_KEY: "16"}}
        )

    async def test_rejects_mismatching_readback(self) -> None:
        api = self._control_api()
        api._async_wui_get_locked = AsyncMock(
            return_value={const.WUI_PUMP_MODE_KEY: "8"}
        )
        api._async_ensure_pump_access_locked = AsyncMock()
        api._async_wui_post = AsyncMock(return_value={})

        original_sleep = api_module.asyncio.sleep
        api_module.asyncio.sleep = AsyncMock()
        try:
            with self.assertRaises(
                api_module.BayrolWriteVerificationError
            ):
                await api.async_set_pump_mode("normal")
        finally:
            api_module.asyncio.sleep = original_sleep

        api._async_wui_post.assert_awaited_once()

    async def test_lost_write_response_is_confirmed_without_retry(
        self,
    ) -> None:
        api = self._control_api()
        api._async_wui_get_locked = AsyncMock(
            side_effect=[
                {const.WUI_PUMP_MODE_KEY: "8"},
                {const.WUI_PUMP_MODE_KEY: "2"},
            ]
        )
        api._async_ensure_pump_access_locked = AsyncMock()
        api._async_wui_post = AsyncMock(
            side_effect=api_module.BayrolConnectionError("lost response")
        )

        self.assertEqual(
            await api.async_set_pump_mode("normal"), "normal"
        )
        api._async_wui_post.assert_awaited_once()

    async def test_submits_only_the_dynamic_access_field(self) -> None:
        api = self._control_api()
        api._async_wui_command_page = AsyncMock(
            side_effect=[
                '<input id="42.9173.code" type="password">',
                f"<script>{const.WUI_PUMP_MODE_KEY}</script>",
            ]
        )
        api._async_wui_post = AsyncMock(return_value={})

        await api._async_ensure_pump_access_locked()

        api._async_wui_post.assert_awaited_once_with(
            {"set": {"42.9173.code": "test-code"}}
        )
        self.assertIs(api._pump_access_granted, True)

    async def test_serializes_parallel_mode_requests(self) -> None:
        api = self._control_api()
        current = {"raw": "8"}
        active_writes = 0
        maximum_active_writes = 0

        async def fake_get(keys):
            return {const.WUI_PUMP_MODE_KEY: current["raw"]}

        async def fake_post(payload):
            nonlocal active_writes, maximum_active_writes
            active_writes += 1
            maximum_active_writes = max(
                maximum_active_writes, active_writes
            )
            await asyncio.sleep(0.01)
            current["raw"] = payload["set"][const.WUI_PUMP_MODE_KEY]
            active_writes -= 1
            return {}

        api._async_wui_get_locked = AsyncMock(side_effect=fake_get)
        api._async_ensure_pump_access_locked = AsyncMock()
        api._async_wui_post = AsyncMock(side_effect=fake_post)

        results = await asyncio.gather(
            api.async_set_pump_mode("normal"),
            api.async_set_pump_mode("high"),
        )

        self.assertEqual(results, ["normal", "high"])
        self.assertEqual(maximum_active_writes, 1)


class ScheduleWriteContractTest(unittest.IsolatedAsyncioTestCase):
    FIELDS = const.WUI_SCHEDULE_FIELDS[2]
    OPERATION_KEY = FIELDS[const.SCHEDULE_FIELD_OPERATION][0]
    WEEKDAYS_KEY = FIELDS[const.SCHEDULE_FIELD_WEEKDAYS][0]
    START_KEY = FIELDS[const.SCHEDULE_FIELD_START][0]
    END_KEY = FIELDS[const.SCHEDULE_FIELD_END][0]

    def _schedule_api(self) -> object:
        return api_module.BayrolApi(
            object(),
            "pool.local",
            502,
            1,
            username="local-user",
            password="local-password",
            schedule_control_enabled=True,
            pump_access_code="test-code",
        )

    def _device(self, api: object, state: dict[str, str]) -> list[dict]:
        """Wire the API to an in-memory device and record every write."""
        writes: list[dict] = []

        async def read_details(keys):
            return {key: state[key] for key in keys}

        async def post(payload):
            writes.append(payload)
            state.update(payload["set"])
            return {"status": {"code": 0}}

        api._async_open_schedule_session_locked = AsyncMock()
        api._async_wui_read_details_locked = AsyncMock(
            side_effect=read_details
        )
        api._async_ensure_pump_access_locked = AsyncMock()
        api._async_wui_command_page = AsyncMock(return_value="")
        api._async_wui_post = AsyncMock(side_effect=post)
        return writes

    def _off_state(self) -> dict[str, str]:
        return {
            self.OPERATION_KEY: "2",
            self.WEEKDAYS_KEY: "0",
            self.START_KEY: "08:00:00",
            self.END_KEY: "08:00:00",
        }

    def test_field_table_matches_the_device_numbering(self) -> None:
        self.assertEqual(
            const.WUI_SCHEDULE_FIELDS[1],
            {
                "operation": ("35.5184.value", "26.5184.0"),
                "weekdays": ("36.5203.value", "26.5203.0"),
                "start": ("40.8533.value", "27.8533.0"),
                "end": ("40.8536.value", "27.8536.0"),
            },
        )
        # The time fields are numbered in two blocks of three.
        self.assertEqual(
            const.WUI_SCHEDULE_FIELDS[4]["start"],
            ("40.8539.value", "27.8539.0"),
        )
        self.assertEqual(
            const.WUI_SCHEDULE_FIELDS[6]["end"],
            ("40.8544.value", "27.8544.0"),
        )
        self.assertEqual(len(const.WUI_SCHEDULE_DETAIL_KEYS), 24)

    def test_normalizes_and_rejects_times(self) -> None:
        self.assertEqual(
            api_module.normalize_schedule_time("06:30"), "06:30:00"
        )
        self.assertEqual(
            api_module.normalize_schedule_time("23:59:59"), "23:59:59"
        )
        for value in ("24:00", "7:00", "12:60", "12:00:60", "", "noon"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    api_module.normalize_schedule_time(value)

    async def test_requires_explicit_schedule_opt_in(self) -> None:
        api = api_module.BayrolApi(
            object(),
            "pool.local",
            502,
            1,
            pump_control_enabled=True,
            pump_access_code="test-code",
        )
        with self.assertRaisesRegex(
            api_module.BayrolWriteError, "disabled"
        ):
            await api.async_set_schedule_interval(
                1,
                weekdays_mask=127,
                start="00:00",
                end="10:00",
                operation="eco",
            )

    async def test_rejects_invalid_requests_before_network_access(
        self,
    ) -> None:
        valid = {
            "weekdays_mask": 127,
            "start": "00:00",
            "end": "10:00",
            "operation": "eco",
        }
        for index, override in (
            (0, {}),
            (7, {}),
            (1, {"weekdays_mask": 128}),
            (1, {"weekdays_mask": -1}),
            (1, {"weekdays_mask": True}),
            (1, {"start": "25:00"}),
            (1, {"end": "10:61"}),
            (1, {"operation": "auto"}),
        ):
            with self.subTest(index=index, override=override):
                api = self._schedule_api()
                api._async_wui_post = AsyncMock()
                api._async_open_schedule_session_locked = AsyncMock()
                with self.assertRaises(ValueError):
                    await api.async_set_schedule_interval(
                        index, **{**valid, **override}
                    )
                api._async_wui_post.assert_not_awaited()
                api._async_open_schedule_session_locked.assert_not_awaited()

    async def test_detail_read_reloads_the_page_and_never_logs_in(
        self,
    ) -> None:
        api = self._schedule_api()
        api._wui_sid = "test-session"
        api._pump_access_granted = True
        api._async_wui_login = AsyncMock()
        api._async_wui_command_page = AsyncMock(
            return_value=f'<span id="{const.WUI_PUMP_MODE_KEY}">'
        )
        # The device omits a value it has already reported on this page.
        api._async_wui_post = AsyncMock(
            return_value={"data": {self.START_KEY: "08:00:00"}}
        )

        with self.assertRaises(api_module.BayrolProtocolError):
            await api._async_wui_read_details_locked(
                (self.START_KEY, self.END_KEY)
            )
        self.assertEqual(
            await api._async_wui_read_details_locked((self.START_KEY,)),
            {self.START_KEY: "08:00:00"},
        )

        api._async_wui_login.assert_not_awaited()
        self.assertEqual(api._wui_sid, "test-session")
        self.assertEqual(api._async_wui_command_page.await_count, 2)
        api._async_wui_command_page.assert_awaited_with(
            const.WUI_PUMP_PAGE_COMMAND
        )
        with self.assertRaisesRegex(ValueError, "allowlist"):
            await api._async_wui_read_details_locked(
                (const.WUI_PUMP_MODE_KEY,)
            )

    async def test_session_open_retries_transport_errors_then_unlocks(
        self,
    ) -> None:
        api = self._schedule_api()
        logins = 0

        async def login():
            nonlocal logins
            logins += 1
            if logins == 1:
                raise api_module.BayrolConnectionError("timeout")
            api._wui_sid = "test-session"

        async def unlock():
            api._pump_access_granted = True

        api._async_wui_login = AsyncMock(side_effect=login)
        api._async_ensure_pump_access_once_locked = AsyncMock(
            side_effect=unlock
        )
        original_sleep = api_module.asyncio.sleep
        api_module.asyncio.sleep = AsyncMock()
        try:
            await api._async_open_schedule_session_locked()
        finally:
            api_module.asyncio.sleep = original_sleep

        self.assertEqual(logins, 2)
        self.assertTrue(api._pump_access_granted)

    async def test_session_open_gives_up_after_bounded_attempts(self) -> None:
        api = self._schedule_api()
        api._async_wui_login = AsyncMock(
            side_effect=api_module.BayrolConnectionError("timeout")
        )
        original_sleep = api_module.asyncio.sleep
        api_module.asyncio.sleep = AsyncMock()
        try:
            with self.assertRaises(api_module.BayrolConnectionError):
                await api._async_open_schedule_session_locked()
        finally:
            api_module.asyncio.sleep = original_sleep
        self.assertEqual(
            api._async_wui_login.await_count,
            const.SCHEDULE_SESSION_ATTEMPTS,
        )

    async def test_rejects_contradictory_or_unverified_intervals(
        self,
    ) -> None:
        for kwargs in (
            dict(weekdays_mask=127, start="10:00", end="10:00", operation="eco"),
            dict(weekdays_mask=127, start="22:00", end="06:00", operation="eco"),
            dict(weekdays_mask=1, start="08:00", end="09:00", operation="off"),
        ):
            with self.subTest(kwargs=kwargs):
                api = self._schedule_api()
                api._async_open_schedule_session_locked = AsyncMock()
                api._async_wui_post = AsyncMock()
                with self.assertRaises(ValueError):
                    await api.async_set_schedule_interval(2, **kwargs)
                api._async_open_schedule_session_locked.assert_not_awaited()
                api._async_wui_post.assert_not_awaited()

    async def test_error_says_when_an_interval_was_left_switched_off(
        self,
    ) -> None:
        api = self._schedule_api()
        state = {
            self.OPERATION_KEY: "4",
            self.WEEKDAYS_KEY: "127",
            self.START_KEY: "02:00:00",
            self.END_KEY: "23:00:00",
        }
        writes = self._device(api, state)
        real_post = api._async_wui_post.side_effect

        async def post(payload):
            # The device takes the switch-off but ignores the new start.
            if self.START_KEY in payload["set"]:
                writes.append(payload)
                return {"status": {"code": 0}}
            return await real_post(payload)

        api._async_wui_post = AsyncMock(side_effect=post)
        original_sleep = api_module.asyncio.sleep
        api_module.asyncio.sleep = AsyncMock()
        try:
            with self.assertRaisesRegex(
                api_module.BayrolWriteError, "interval 2 was switched off"
            ):
                await api.async_set_schedule_interval(
                    2,
                    weekdays_mask=127,
                    start="00:00",
                    end="23:00",
                    operation="eco",
                )
        finally:
            api_module.asyncio.sleep = original_sleep
        self.assertEqual(state[self.WEEKDAYS_KEY], "0")
        self.assertIsNone(api._wui_timeout_override)
        self.assertIsNone(api._schedule_write_armed)

    async def test_first_step_failure_is_reported_unchanged(self) -> None:
        api = self._schedule_api()
        self._device(api, self._off_state())
        api._async_wui_post = AsyncMock(return_value={"status": {"code": 0}})
        original_sleep = api_module.asyncio.sleep
        api_module.asyncio.sleep = AsyncMock()
        try:
            with self.assertRaises(
                api_module.BayrolWriteVerificationError
            ):
                await api.async_set_schedule_interval(
                    2,
                    weekdays_mask=127,
                    start="10:00",
                    end="14:00",
                    operation="normal",
                )
        finally:
            api_module.asyncio.sleep = original_sleep

    async def test_schedule_set_is_refused_unless_armed(self) -> None:
        api = self._schedule_api()
        api._wui_sid = "test-session"
        api._pump_access_granted = True
        with self.assertRaisesRegex(ValueError, "allowlist"):
            await api._async_wui_post(
                {"set": {self.START_KEY: "06:00:00"}}
            )
        api._schedule_write_armed = (self.START_KEY, "06:00:00")
        for payload in (
            {"set": {self.START_KEY: "07:00:00"}},
            {"set": {self.END_KEY: "06:00:00"}},
            {"set": {"34.3001.value": "7.4"}},
            {"set": {self.START_KEY: "06:00:00", self.END_KEY: "07:00:00"}},
        ):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(ValueError, "allowlist"):
                    await api._async_wui_post(payload)

    async def test_editor_pages_need_the_schedule_opt_in(self) -> None:
        api = api_module.BayrolApi(
            object(),
            "pool.local",
            502,
            1,
            pump_control_enabled=True,
            pump_access_code="test-code",
        )
        api._wui_sid = "test-session"
        with self.assertRaisesRegex(ValueError, "allowlist"):
            await api._async_wui_command_page("27.8533.0")

    async def test_activates_interval_with_weekdays_written_last(
        self,
    ) -> None:
        api = self._schedule_api()
        state = self._off_state()
        writes = self._device(api, state)

        confirmed = await api.async_set_schedule_interval(
            2,
            weekdays_mask=127,
            start="10:00",
            end="14:00",
            operation="normal",
        )

        # The operation already matches and is therefore not written.
        self.assertEqual(
            writes,
            [
                {"set": {self.START_KEY: "10:00:00"}},
                {"set": {self.END_KEY: "14:00:00"}},
                {"set": {self.WEEKDAYS_KEY: "127"}},
            ],
        )
        self.assertEqual(
            [call.args[0] for call in api._async_wui_command_page.await_args_list],
            ["27.8534.0", "27.8537.0", "26.5204.0"],
        )
        self.assertEqual(
            confirmed,
            {
                "operation": "2",
                "start": "10:00:00",
                "end": "14:00:00",
                "weekdays": "127",
            },
        )
        self.assertIsNone(api._schedule_write_armed)

    async def test_switching_off_writes_weekdays_first(self) -> None:
        api = self._schedule_api()
        state = {
            self.OPERATION_KEY: "4",
            self.WEEKDAYS_KEY: "127",
            self.START_KEY: "02:00:00",
            self.END_KEY: "23:00:00",
        }
        writes = self._device(api, state)

        await api.async_set_schedule_interval(
            2,
            weekdays_mask=0,
            start="08:00",
            end="08:00",
            operation="normal",
        )

        self.assertEqual(writes[0], {"set": {self.WEEKDAYS_KEY: "0"}})
        self.assertEqual(len(writes), 4)

    async def test_active_interval_is_switched_off_while_reprogrammed(
        self,
    ) -> None:
        api = self._schedule_api()
        state = {
            self.OPERATION_KEY: "4",
            self.WEEKDAYS_KEY: "127",
            self.START_KEY: "02:00:00",
            self.END_KEY: "23:00:00",
        }
        writes = self._device(api, state)

        await api.async_set_schedule_interval(
            2,
            weekdays_mask=127,
            start="00:00",
            end="23:00",
            operation="eco",
        )

        self.assertEqual(
            writes,
            [
                {"set": {self.WEEKDAYS_KEY: "0"}},
                {"set": {self.START_KEY: "00:00:00"}},
                {"set": {self.WEEKDAYS_KEY: "127"}},
            ],
        )

    async def test_only_weekdays_change_needs_one_write(self) -> None:
        api = self._schedule_api()
        state = {
            self.OPERATION_KEY: "4",
            self.WEEKDAYS_KEY: "127",
            self.START_KEY: "02:00:00",
            self.END_KEY: "23:00:00",
        }
        writes = self._device(api, state)

        await api.async_set_schedule_interval(
            2,
            weekdays_mask=31,
            start="02:00",
            end="23:00",
            operation="eco",
        )

        self.assertEqual(writes, [{"set": {self.WEEKDAYS_KEY: "31"}}])

    async def test_access_is_renewed_before_every_field(self) -> None:
        api = self._schedule_api()
        writes = self._device(api, self._off_state())

        await api.async_set_schedule_interval(
            2,
            weekdays_mask=127,
            start="10:00",
            end="14:00",
            operation="normal",
        )

        api._async_open_schedule_session_locked.assert_awaited_once()
        self.assertEqual(
            api._async_ensure_pump_access_locked.await_count, len(writes)
        )

    async def test_unchanged_interval_writes_nothing(self) -> None:
        api = self._schedule_api()
        writes = self._device(api, self._off_state())

        await api.async_set_schedule_interval(
            2,
            weekdays_mask=0,
            start="08:00",
            end="08:00",
            operation="normal",
        )

        self.assertEqual(writes, [])
        api._async_wui_command_page.assert_not_awaited()

    async def test_stops_without_retry_when_readback_mismatches(
        self,
    ) -> None:
        api = self._schedule_api()
        state = self._off_state()

        async def read_details(keys):
            return {key: state[key] for key in keys}

        api._async_open_schedule_session_locked = AsyncMock()
        api._async_wui_read_details_locked = AsyncMock(
            side_effect=read_details
        )
        api._async_ensure_pump_access_locked = AsyncMock()
        api._async_wui_command_page = AsyncMock(return_value="")
        # The device acknowledges but does not apply the value.
        api._async_wui_post = AsyncMock(return_value={"status": {"code": 0}})

        original_sleep = api_module.asyncio.sleep
        api_module.asyncio.sleep = AsyncMock()
        try:
            with self.assertRaises(
                api_module.BayrolWriteVerificationError
            ):
                await api.async_set_schedule_interval(
                    2,
                    weekdays_mask=127,
                    start="10:00",
                    end="14:00",
                    operation="normal",
                )
        finally:
            api_module.asyncio.sleep = original_sleep

        # Only the first differing field was attempted, exactly once.
        api._async_wui_post.assert_awaited_once_with(
            {"set": {self.START_KEY: "10:00:00"}}
        )

    async def test_lost_write_response_is_confirmed_without_retry(
        self,
    ) -> None:
        api = self._schedule_api()
        state = self._off_state()
        state[self.END_KEY] = "14:00:00"

        async def read_details(keys):
            return {key: state[key] for key in keys}

        async def post(payload):
            state.update(payload["set"])
            raise api_module.BayrolConnectionError("timeout")

        api._async_open_schedule_session_locked = AsyncMock()
        api._async_wui_read_details_locked = AsyncMock(
            side_effect=read_details
        )
        api._async_ensure_pump_access_locked = AsyncMock()
        api._async_wui_command_page = AsyncMock(return_value="")
        api._async_wui_post = AsyncMock(side_effect=post)

        confirmed = await api.async_set_schedule_interval(
            2,
            weekdays_mask=0,
            start="10:00",
            end="14:00",
            operation="normal",
        )

        self.assertEqual(confirmed["start"], "10:00:00")
        api._async_wui_post.assert_awaited_once()


class BackwashScheduleContractTest(unittest.IsolatedAsyncioTestCase):
    CYCLE_KEY = const.WUI_BACKWASH_SCHEDULE_FIELDS["cycle"][0]
    WEEKDAYS_KEY = const.WUI_BACKWASH_SCHEDULE_FIELDS["weekdays"][0]
    START_KEY = const.WUI_BACKWASH_SCHEDULE_FIELDS["start"][0]

    def _api(self) -> object:
        return api_module.BayrolApi(
            object(),
            "pool.local",
            502,
            1,
            username="local-user",
            password="local-password",
            schedule_control_enabled=True,
            pump_access_code="test-code",
        )

    def _device(self, api: object, state: dict[str, str]) -> list[dict]:
        writes: list[dict] = []

        async def read():
            return dict(state)

        async def post(payload):
            writes.append(payload)
            names = {
                key: name
                for name, (key, _e) in const.WUI_BACKWASH_SCHEDULE_FIELDS.items()
            }
            for key, value in payload["set"].items():
                state[names[key]] = value
            return {"status": {"code": 0}}

        api._async_open_schedule_session_locked = AsyncMock()
        api._async_read_backwash_schedule_locked = AsyncMock(side_effect=read)
        api._async_unlock_backwash_editor_locked = AsyncMock(return_value="")
        api._async_wui_post = AsyncMock(side_effect=post)
        return writes

    def test_field_table_matches_the_device(self) -> None:
        self.assertEqual(
            const.WUI_BACKWASH_SCHEDULE_FIELDS,
            {
                "cycle": ("35.5695.value", "26.5695.0"),
                "weekdays": ("36.5694.value", "26.5694.0"),
                "start": ("40.8653.value", "27.8653.0"),
            },
        )
        self.assertEqual(
            const.WUI_BACKWASH_CYCLE_VALUES,
            {"weekly": "1", "every_2_weeks": "2", "every_3_weeks": "4"},
        )

    def test_reads_inline_page_values(self) -> None:
        parser = sys.modules[f"{PACKAGE}.parser"]
        page = (
            '<span id="41.10007.value">03.12.2026</span>'
            "<span id='41.10005.value'> 10.12.2026 </span>"
            '<span class="x" id="41.10006.value" title="t">01.01.2011</span>'
            '<span data-id="41.1.value" id="other">9</span>'
        )
        self.assertEqual(
            parser.parse_wui_page_values(page),
            {
                "41.10007.value": "03.12.2026",
                "41.10005.value": "10.12.2026",
                "41.10006.value": "01.01.2011",
            },
        )

    async def test_requires_opt_in_for_read_and_write(self) -> None:
        api = api_module.BayrolApi(
            object(), "pool.local", 502, 1, pump_access_code="test-code"
        )
        with self.assertRaises(api_module.BayrolWriteError):
            await api.async_get_backwash_schedule()
        with self.assertRaises(api_module.BayrolWriteError):
            await api.async_set_backwash_schedule(
                cycle="weekly", weekdays_mask=8, start="15:00"
            )

    async def test_rejects_invalid_requests_before_network_access(
        self,
    ) -> None:
        valid = {"cycle": "every_2_weeks", "weekdays_mask": 8, "start": "15:00"}
        for override in (
            {"cycle": "daily"},
            {"weekdays_mask": 0},
            {"weekdays_mask": 128},
            {"weekdays_mask": True},
            {"start": "24:00"},
            {"start": "15:00:30"},
            {"start": "3pm"},
        ):
            with self.subTest(override=override):
                api = self._api()
                api._async_open_schedule_session_locked = AsyncMock()
                api._async_wui_post = AsyncMock()
                with self.assertRaises(ValueError):
                    await api.async_set_backwash_schedule(
                        **{**valid, **override}
                    )
                api._async_open_schedule_session_locked.assert_not_awaited()
                api._async_wui_post.assert_not_awaited()

    async def test_writes_only_changed_fields_once(self) -> None:
        api = self._api()
        state = {"cycle": "1", "weekdays": "8", "start": "15:00"}
        writes = self._device(api, state)

        confirmed = await api.async_set_backwash_schedule(
            cycle="every_2_weeks", weekdays_mask=8, start="15:00:00"
        )

        self.assertEqual(writes, [{"set": {self.CYCLE_KEY: "2"}}])
        api._async_unlock_backwash_editor_locked.assert_awaited_once_with(
            "26.5695.0"
        )
        self.assertEqual(confirmed["cycle"], "2")
        self.assertIsNone(api._schedule_write_armed)

    async def test_unchanged_timer_writes_nothing(self) -> None:
        api = self._api()
        writes = self._device(
            api, {"cycle": "2", "weekdays": "8", "start": "15:00"}
        )
        await api.async_set_backwash_schedule(
            cycle="every_2_weeks", weekdays_mask=8, start="15:00"
        )
        self.assertEqual(writes, [])

    async def test_stops_without_retry_when_readback_mismatches(
        self,
    ) -> None:
        api = self._api()
        state = {"cycle": "1", "weekdays": "8", "start": "15:00"}
        self._device(api, state)
        # The device acknowledges but does not apply the value.
        api._async_wui_post = AsyncMock(return_value={"status": {"code": 0}})
        original_sleep = api_module.asyncio.sleep
        api_module.asyncio.sleep = AsyncMock()
        try:
            with self.assertRaises(
                api_module.BayrolWriteVerificationError
            ):
                await api.async_set_backwash_schedule(
                    cycle="every_2_weeks", weekdays_mask=1, start="09:00"
                )
        finally:
            api_module.asyncio.sleep = original_sleep
        api._async_wui_post.assert_awaited_once_with(
            {"set": {self.WEEKDAYS_KEY: "1"}}
        )

    async def test_backwash_set_is_refused_unless_armed(self) -> None:
        api = self._api()
        api._wui_sid = "test-session"
        api._pump_access_granted = True
        with self.assertRaisesRegex(ValueError, "allowlist"):
            await api._async_wui_post({"set": {self.CYCLE_KEY: "2"}})
        with self.assertRaisesRegex(ValueError, "allowlist"):
            await api._async_wui_post({"set": {"60.5836.value": "2"}})

    async def test_editor_enters_code_only_when_asked(self) -> None:
        api = self._api()
        api._wui_sid = "test-session"
        api._async_wui_command_page = AsyncMock(
            side_effect=[
                '<span id="42.8026.code"></span> 42.8026.code',
                "wui.write(1,'35.5695.value', l_value)",
            ]
        )
        api._async_wui_post = AsyncMock(return_value={"status": {"code": 0}})
        await api._async_unlock_backwash_editor_locked("26.5695.0")
        api._async_wui_post.assert_awaited_once_with(
            {"set": {"42.8026.code": "test-code"}}
        )
        with self.assertRaisesRegex(ValueError, "allowlist"):
            await api._async_unlock_backwash_editor_locked("26.5836.0")


class BackwashStartWriteContractTest(unittest.IsolatedAsyncioTestCase):
    def _control_api(self) -> object:
        api = api_module.BayrolApi(
            object(),
            "pool.local",
            502,
            1,
            username="local-user",
            password="local-password",
            backwash_control_enabled=True,
        )
        api._async_ensure_backwash_page_locked = AsyncMock()
        return api

    async def test_requires_explicit_backwash_opt_in(self) -> None:
        api = api_module.BayrolApi(object(), "pool.local", 502, 1)
        api._async_wui_post = AsyncMock()
        with self.assertRaisesRegex(
            api_module.BayrolWriteError, "disabled"
        ):
            await api.async_start_backwash()
        api._async_wui_post.assert_not_awaited()

    async def test_rejects_second_start_while_confirmation_pending(
        self,
    ) -> None:
        api = self._control_api()
        api._backwash_command_pending = True
        api._async_wui_post = AsyncMock()

        with self.assertRaisesRegex(
            api_module.BayrolWriteError, "already pending"
        ):
            await api.async_start_backwash()

        api._async_wui_post.assert_not_awaited()

    async def test_writes_exact_start_once_and_confirms_running(
        self,
    ) -> None:
        api = self._control_api()
        api._async_wui_get_locked = AsyncMock(
            side_effect=[
                {
                    const.WUI_BACKWASH_MODE_KEY: "1",
                    const.WUI_BACKWASH_STATUS_KEY: "1",
                    const.WUI_PUMP_STATUS_KEY: "0",
                },
                {const.WUI_BACKWASH_STATUS_KEY: "0"},
            ]
        )
        api._async_wui_post = AsyncMock(return_value={})

        self.assertIs(await api.async_start_backwash(), True)
        api._async_wui_post.assert_awaited_once_with(
            {
                "set": {
                    const.WUI_BACKWASH_START_KEY:
                        const.WUI_BACKWASH_START_VALUE
                }
            }
        )
        api._async_ensure_backwash_page_locked.assert_awaited_once()

    async def test_requires_start_function_on_backwash_page(self) -> None:
        api = self._control_api()
        del api._async_ensure_backwash_page_locked
        api._async_wui_command_page = AsyncMock(
            return_value=(
                f"<script>{const.WUI_BACKWASH_MODE_KEY} "
                f"{const.WUI_BACKWASH_START_KEY}</script>"
            )
        )

        await api._async_ensure_backwash_page_locked()

        api._async_wui_command_page.assert_awaited_once_with(
            const.WUI_BACKWASH_PAGE_COMMAND
        )

    async def test_rejects_backwash_page_without_start_function(
        self,
    ) -> None:
        api = self._control_api()
        del api._async_ensure_backwash_page_locked
        api._async_wui_command_page = AsyncMock(
            return_value=f"<script>{const.WUI_BACKWASH_MODE_KEY}</script>"
        )
        api._async_wui_get_locked = AsyncMock(return_value={})

        with self.assertRaises(api_module.BayrolAuthenticationError):
            await api._async_ensure_backwash_page_locked()
        # The page is tried once more in a renewed session, never more.
        self.assertEqual(api._async_wui_command_page.await_count, 2)
        self.assertIsNone(api._wui_sid)

    async def test_never_retries_failed_start_write(self) -> None:
        api = self._control_api()
        api._async_wui_get_locked = AsyncMock(
            return_value={
                const.WUI_BACKWASH_MODE_KEY: "1",
                const.WUI_BACKWASH_STATUS_KEY: "1",
                const.WUI_PUMP_STATUS_KEY: "0",
            }
        )
        api._async_wui_post = AsyncMock(
            side_effect=api_module.BayrolConnectionError("timeout")
        )

        original_sleep = api_module.asyncio.sleep
        api_module.asyncio.sleep = AsyncMock()
        try:
            with self.assertRaises(api_module.BayrolWriteError):
                await api.async_start_backwash()
        finally:
            api_module.asyncio.sleep = original_sleep
        api._async_wui_post.assert_awaited_once()

    async def test_lost_start_response_is_confirmed_without_retry(
        self,
    ) -> None:
        api = self._control_api()
        api._async_wui_get_locked = AsyncMock(
            side_effect=[
                {
                    const.WUI_BACKWASH_MODE_KEY: "1",
                    const.WUI_BACKWASH_STATUS_KEY: "1",
                    const.WUI_PUMP_STATUS_KEY: "0",
                },
                {const.WUI_BACKWASH_STATUS_KEY: "0"},
            ]
        )
        api._async_wui_post = AsyncMock(
            side_effect=api_module.BayrolConnectionError("lost response")
        )

        self.assertIs(await api.async_start_backwash(), True)
        api._async_wui_post.assert_awaited_once()

    async def test_elevated_pump_operation_confirms_delayed_start(
        self,
    ) -> None:
        api = self._control_api()
        api._async_wui_get_locked = AsyncMock(
            side_effect=[
                {
                    const.WUI_BACKWASH_MODE_KEY: "1",
                    const.WUI_BACKWASH_STATUS_KEY: "1",
                    const.WUI_PUMP_STATUS_KEY: "0",
                },
                {
                    const.WUI_BACKWASH_STATUS_KEY: "1",
                    const.WUI_PUMP_STATUS_KEY: "0",
                    const.WUI_PUMP_ACTIVE_TEXT_KEY:
                        "Filterpumpe (erhöht)",
                },
            ]
        )
        api._async_wui_post = AsyncMock(return_value={})

        self.assertIs(await api.async_start_backwash(), True)
        api._async_wui_post.assert_awaited_once()

    async def test_already_elevated_pump_does_not_confirm_a_start(
        self,
    ) -> None:
        api = self._control_api()
        elevated = {
            const.WUI_BACKWASH_MODE_KEY: "1",
            const.WUI_BACKWASH_STATUS_KEY: "1",
            const.WUI_PUMP_STATUS_KEY: "0",
            const.WUI_PUMP_ACTIVE_TEXT_KEY: "Filterpumpe (erhöht)",
        }
        # A timer interval already runs the pump at increased power and the
        # backwash status never lights up.
        api._async_wui_get_locked = AsyncMock(return_value=elevated)
        api._async_wui_post = AsyncMock(return_value={})
        original_sleep = api_module.asyncio.sleep
        api_module.asyncio.sleep = AsyncMock()
        try:
            with self.assertRaises(api_module.BayrolWriteError):
                await api.async_start_backwash()
        finally:
            api_module.asyncio.sleep = original_sleep
        api._async_wui_post.assert_awaited_once()

    async def test_rejects_unsafe_device_state_before_write(self) -> None:
        for key, value in (
            (const.WUI_BACKWASH_MODE_KEY, "2"),
            (const.WUI_BACKWASH_STATUS_KEY, "0"),
            (const.WUI_PUMP_STATUS_KEY, "1"),
        ):
            api = self._control_api()
            current = {
                const.WUI_BACKWASH_MODE_KEY: "1",
                const.WUI_BACKWASH_STATUS_KEY: "1",
                const.WUI_PUMP_STATUS_KEY: "0",
            }
            current[key] = value
            api._async_wui_get_locked = AsyncMock(return_value=current)
            api._async_wui_post = AsyncMock()
            with self.subTest(key=key):
                with self.assertRaises(api_module.BayrolWriteError):
                    await api.async_start_backwash()
                api._async_wui_post.assert_not_awaited()

    async def test_failed_confirmation_does_not_repeat_write(self) -> None:
        api = self._control_api()
        current = {
            const.WUI_BACKWASH_MODE_KEY: "1",
            const.WUI_BACKWASH_STATUS_KEY: "1",
            const.WUI_PUMP_STATUS_KEY: "0",
        }
        api._async_wui_get_locked = AsyncMock(
            side_effect=[
                current,
                *(
                    {
                        const.WUI_BACKWASH_STATUS_KEY: "1",
                        const.WUI_PUMP_STATUS_KEY: "0",
                        const.WUI_PUMP_ACTIVE_TEXT_KEY:
                            "Filterpumpe (Normal-Betrieb)",
                    }
                    for _ in range(const.BACKWASH_CONFIRM_ATTEMPTS)
                ),
            ]
        )
        api._async_wui_post = AsyncMock(return_value={})
        original_sleep = api_module.asyncio.sleep
        api_module.asyncio.sleep = AsyncMock()
        try:
            with self.assertRaises(
                api_module.BayrolWriteVerificationError
            ):
                await api.async_start_backwash()
        finally:
            api_module.asyncio.sleep = original_sleep
        api._async_wui_post.assert_awaited_once()
