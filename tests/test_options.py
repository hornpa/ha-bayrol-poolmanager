"""Tests for guarded PoolManager option normalization."""

from __future__ import annotations

import ast
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from typing import ClassVar

COMPONENT = (
    Path(__file__).parents[1]
    / "custom_components"
    / "bayrol_poolmanager"
)
PACKAGE = "bayrol_options_test"
package = types.ModuleType(PACKAGE)
package.__path__ = [str(COMPONENT)]
sys.modules[PACKAGE] = package


def _load(name: str):
    path = COMPONENT / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"{PACKAGE}.{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


const = _load("const")
options = _load("options")


class OptionsNormalizationTest(unittest.TestCase):
    base_data: ClassVar[dict[str, object]] = {
        "host": "pool.local",
        "username": "local-user",
    }
    base_options: ClassVar[dict[str, object]] = {
        const.CONF_REDOX_ENABLED: False,
        const.CONF_SCAN_INTERVAL: 75,
    }

    def test_enable_requires_access_code(self) -> None:
        user_input = {
            **self.base_options,
            const.CONF_PUMP_CONTROL_ENABLED: True,
        }
        with self.assertRaises(options.PumpAccessCodeRequiredError):
            options.prepare_options_update(self.base_data, user_input)

    def test_enable_stores_code_only_in_entry_data(self) -> None:
        user_input = {
            **self.base_options,
            const.CONF_PUMP_CONTROL_ENABLED: True,
            const.CONF_PUMP_ACCESS_CODE: "  test-code  ",
        }
        data, normalized = options.prepare_options_update(
            self.base_data, user_input
        )
        self.assertEqual(data[const.CONF_PUMP_ACCESS_CODE], "test-code")
        self.assertNotIn(const.CONF_PUMP_ACCESS_CODE, normalized)
        self.assertTrue(normalized[const.CONF_PUMP_CONTROL_ENABLED])

    def test_blank_code_preserves_existing_code_while_enabled(self) -> None:
        data, normalized = options.prepare_options_update(
            {**self.base_data, const.CONF_PUMP_ACCESS_CODE: "stored-code"},
            {
                **self.base_options,
                const.CONF_PUMP_CONTROL_ENABLED: True,
                const.CONF_PUMP_ACCESS_CODE: "",
            },
        )
        self.assertEqual(data[const.CONF_PUMP_ACCESS_CODE], "stored-code")
        self.assertNotIn(const.CONF_PUMP_ACCESS_CODE, normalized)

    def test_disable_removes_stored_code(self) -> None:
        data, normalized = options.prepare_options_update(
            {**self.base_data, const.CONF_PUMP_ACCESS_CODE: "stored-code"},
            {
                **self.base_options,
                const.CONF_PUMP_CONTROL_ENABLED: False,
            },
        )
        self.assertNotIn(const.CONF_PUMP_ACCESS_CODE, data)
        self.assertFalse(normalized[const.CONF_PUMP_CONTROL_ENABLED])

    def test_schedule_control_alone_requires_and_keeps_code(self) -> None:
        user_input = {
            **self.base_options,
            const.CONF_PUMP_CONTROL_ENABLED: False,
            const.CONF_SCHEDULE_CONTROL_ENABLED: True,
        }
        with self.assertRaises(options.PumpAccessCodeRequiredError):
            options.prepare_options_update(self.base_data, user_input)

        new_data, new_options = options.prepare_options_update(
            {**self.base_data, const.CONF_PUMP_ACCESS_CODE: "test-code"},
            user_input,
        )
        self.assertEqual(new_data[const.CONF_PUMP_ACCESS_CODE], "test-code")
        self.assertNotIn(const.CONF_PUMP_ACCESS_CODE, new_options)

    def test_disabling_both_write_scopes_removes_code(self) -> None:
        user_input = {
            **self.base_options,
            const.CONF_PUMP_CONTROL_ENABLED: False,
            const.CONF_SCHEDULE_CONTROL_ENABLED: False,
        }
        new_data, _ = options.prepare_options_update(
            {**self.base_data, const.CONF_PUMP_ACCESS_CODE: "test-code"},
            user_input,
        )
        self.assertNotIn(const.CONF_PUMP_ACCESS_CODE, new_data)


class ReloadArchitectureTest(unittest.TestCase):
    def test_options_flow_uses_single_reload_architecture(self) -> None:
        flow_tree = ast.parse((COMPONENT / "config_flow.py").read_text())
        options_flow = next(
            node
            for node in flow_tree.body
            if isinstance(node, ast.ClassDef)
            and node.name == "BayrolOptionsFlow"
        )
        self.assertEqual(
            ast.unparse(options_flow.bases[0]),
            "config_entries.OptionsFlowWithReload",
        )

        init_tree = ast.parse((COMPONENT / "__init__.py").read_text())
        calls = [
            ast.unparse(node.func)
            for node in ast.walk(init_tree)
            if isinstance(node, ast.Call)
        ]
        self.assertNotIn("entry.add_update_listener", calls)


if __name__ == "__main__":
    unittest.main()
