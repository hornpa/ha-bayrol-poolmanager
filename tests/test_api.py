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
                {"data": {const.WUI_PUMP_MODE_KEY: "8"}},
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

        with self.assertRaises(api_module.BayrolAuthenticationError):
            await api._async_ensure_backwash_page_locked()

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
