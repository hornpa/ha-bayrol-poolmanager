"""Tests for the standalone BAYROL protocol parsers."""

from __future__ import annotations

import importlib.util
import struct
import sys
import unittest
from pathlib import Path

PARSER_PATH = (
    Path(__file__).parents[1]
    / "custom_components"
    / "bayrol_poolmanager"
    / "parser.py"
)
SPEC = importlib.util.spec_from_file_location("bayrol_parser", PARSER_PATH)
assert SPEC is not None and SPEC.loader is not None
parser = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = parser
SPEC.loader.exec_module(parser)


class ModbusParserTest(unittest.TestCase):
    def test_builds_fc04_single_register_request(self) -> None:
        request = parser.build_modbus_read_request(7, 1, 4, 4001)
        self.assertEqual(
            request,
            struct.pack(">HHHBBHH", 7, 0, 6, 1, 4, 4001, 1),
        )

    def test_parses_single_register_response(self) -> None:
        response = struct.pack(
            ">HHHBBBBB", 7, 0, 5, 1, 4, 2, 0x02, 0xD5
        )
        value = parser.parse_modbus_read_response(
            response,
            expected_transaction_id=7,
            expected_unit_id=1,
            expected_function_code=4,
        )
        self.assertEqual(value, 725)

    def test_rejects_modbus_exception(self) -> None:
        response = struct.pack(">HHHBBB", 7, 0, 3, 1, 0x84, 2)
        with self.assertRaises(parser.BayrolProtocolError):
            parser.parse_modbus_read_response(
                response,
                expected_transaction_id=7,
                expected_unit_id=1,
                expected_function_code=4,
            )


class XmlParserTest(unittest.TestCase):
    def test_parses_only_active_alarms(self) -> None:
        xml = (
            '<root><item id="2003" active="1" label="Kein Durchfluss"/>'
            '<item id="2012" active="0" label="Kanister leer"/>'
            '<item id="2034" active="1" label="Batterie"/></root>'
        )
        self.assertEqual(
            parser.parse_alarm_overview(xml),
            {2003: "Kein Durchfluss", 2034: "Batterie"},
        )

    def test_parses_decimal_comma_liters(self) -> None:
        self.assertEqual(
            parser.parse_canister_liters(
                '<item label="Niveau-Warnung (4,7 l)"/>'
            ),
            4.7,
        )

    def test_rejects_malformed_alarm_xml(self) -> None:
        with self.assertRaises(parser.BayrolProtocolError):
            parser.parse_alarm_overview("<root><item></root>")

    def test_returns_none_without_liter_value(self) -> None:
        self.assertIsNone(
            parser.parse_canister_liters('<item label="Niveau-Warnung"/>')
        )

    def test_extracts_wui_sid(self) -> None:
        self.assertEqual(
            parser.parse_wui_sid(
                "<script>wui.init('opaque-session',false);</script>"
            ),
            "opaque-session",
        )

    def test_rejects_page_without_wui_sid(self) -> None:
        with self.assertRaises(parser.BayrolProtocolError):
            parser.parse_wui_sid("<html>Login</html>")

    def test_extracts_session_specific_pump_access_field(self) -> None:
        self.assertEqual(
            parser.parse_wui_access_code_field(
                '<input id="42.9173.code" type="password">'
            ),
            "42.9173.code",
        )

    def test_rejects_ambiguous_pump_access_fields(self) -> None:
        with self.assertRaises(parser.BayrolProtocolError):
            parser.parse_wui_access_code_field(
                "42.100.code 42.101.code"
            )

    def test_maps_addon_led_status_without_hiding_warnings(self) -> None:
        self.assertIs(parser.parse_addon_led_running("0"), True)
        self.assertIs(parser.parse_addon_led_running("1"), False)
        self.assertIsNone(parser.parse_addon_led_running("2"))
        self.assertIsNone(parser.parse_addon_led_running("3"))

    def test_rejects_unknown_addon_led_status(self) -> None:
        with self.assertRaises(parser.BayrolProtocolError):
            parser.parse_addon_led_running("4")

    def test_cleans_short_wui_html_text(self) -> None:
        self.assertEqual(
            parser.clean_wui_text(
                "Filterpumpe&nbsp;(<b>Normal-Betrieb</b>)"
            ),
            "Filterpumpe (Normal-Betrieb)",
        )


class WuiNormalizationTest(unittest.TestCase):
    def test_normalizes_actual_pump_operations(self) -> None:
        self.assertEqual(
            parser.parse_pump_operation(
                "Filterpumpe (Normal-Betrieb)", True
            ),
            "normal",
        )
        self.assertEqual(
            parser.parse_pump_operation("Filterpumpe (erhöht)", True),
            "elevated",
        )
        self.assertEqual(
            parser.parse_pump_operation("Filterpumpe", False), "off"
        )

    def test_unknown_active_operation_stays_visible(self) -> None:
        self.assertEqual(
            parser.parse_pump_operation("Filterpumpe (Turbo)", True),
            "active",
        )
        self.assertEqual(
            parser.parse_pump_operation("Neues Firmware-Label", None),
            "unknown",
        )

    def test_parses_active_schedule_structure(self) -> None:
        self.assertEqual(
            parser.parse_schedule_interval(
                "Zeitintervall 1 (Montag - Sonntag, 08:00-21:00, "
                "Normal-Betrieb)",
                1,
            ),
            {
                "index": 1,
                "enabled": True,
                "weekdays": "Montag - Sonntag",
                "start": "08:00",
                "end": "21:00",
                "operation": "normal",
                "raw": (
                    "Zeitintervall 1 (Montag - Sonntag, 08:00-21:00, "
                    "Normal-Betrieb)"
                ),
            },
        )

    def test_parses_disabled_schedule(self) -> None:
        parsed = parser.parse_schedule_interval(
            "Zeitintervall 2 (Aus)", 2
        )
        self.assertEqual(parsed["index"], 2)
        self.assertIs(parsed["enabled"], False)
        self.assertEqual(parsed["operation"], "off")

    def test_keeps_unknown_schedule_raw_value(self) -> None:
        parsed = parser.parse_schedule_interval(
            "Firmware 10 schedule syntax", 4
        )
        self.assertIsNone(parsed["enabled"])
        self.assertEqual(parsed["index"], 4)
        self.assertEqual(parsed["raw"], "Firmware 10 schedule syntax")


if __name__ == "__main__":
    unittest.main()
