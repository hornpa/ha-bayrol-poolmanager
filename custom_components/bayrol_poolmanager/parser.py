"""Pure protocol and XML parsers for BAYROL PoolManager."""

from __future__ import annotations

import html
import re
import struct
import xml.etree.ElementTree as ET

_LITER_RE = re.compile(r"\(\s*([0-9]+(?:[.,][0-9]+)?)\s*l\s*\)", re.I)
_WUI_SID_RE = re.compile(r"""wui\.init\(['"]([^'"]+)['"]""")
_WUI_ACCESS_CODE_FIELD_RE = re.compile(r"\b(42\.[0-9]+\.code)\b")
_SCHEDULE_RE = re.compile(
    r"^Zeitintervall\s+(?P<index>\d+)\s*\((?P<body>.*)\)$",
    re.I,
)
_ACTIVE_SCHEDULE_RE = re.compile(
    r"^(?P<weekdays>.+?),\s*"
    r"(?P<start>\d{1,2}:\d{2})\s*[-–]\s*"
    r"(?P<end>\d{1,2}:\d{2})\s*,\s*"
    r"(?P<operation>.+)$"
)


class BayrolProtocolError(Exception):
    """Raised when a PoolManager response violates the expected protocol."""


def build_modbus_read_request(
    transaction_id: int,
    unit_id: int,
    function_code: int,
    address: int,
) -> bytes:
    """Build a Modbus-TCP request for exactly one register."""
    if function_code not in (3, 4):
        raise ValueError("Only Modbus read function codes 3 and 4 are allowed")
    pdu = struct.pack(">BHH", function_code, address, 1)
    return (
        struct.pack(
            ">HHHB",
            transaction_id & 0xFFFF,
            0,
            len(pdu) + 1,
            unit_id,
        )
        + pdu
    )


def parse_modbus_read_response(
    response: bytes,
    *,
    expected_transaction_id: int,
    expected_unit_id: int,
    expected_function_code: int,
) -> int:
    """Validate a complete Modbus-TCP response and return its register value."""
    if len(response) < 9:
        raise BayrolProtocolError("Modbus response is too short")

    transaction_id, protocol_id, length, unit_id = struct.unpack(
        ">HHHB", response[:7]
    )
    if transaction_id != expected_transaction_id:
        raise BayrolProtocolError("Unexpected Modbus transaction ID")
    if protocol_id != 0:
        raise BayrolProtocolError("Unexpected Modbus protocol ID")
    if unit_id != expected_unit_id:
        raise BayrolProtocolError("Unexpected Modbus unit ID")
    if len(response) != 6 + length:
        raise BayrolProtocolError("Invalid Modbus response length")

    pdu = response[7:]
    response_function = pdu[0]
    if response_function == (expected_function_code | 0x80):
        exception_code = pdu[1] if len(pdu) > 1 else -1
        raise BayrolProtocolError(
            f"Modbus exception response {exception_code}"
        )
    if response_function != expected_function_code:
        raise BayrolProtocolError("Unexpected Modbus function code")
    if len(pdu) != 4 or pdu[1] != 2:
        raise BayrolProtocolError("Expected exactly one Modbus register")
    return struct.unpack(">H", pdu[2:4])[0]


def parse_alarm_overview(xml_body: bytes | str) -> dict[int, str]:
    """Return active alarm IDs and their labels from XML item 1.1092."""
    try:
        root = ET.fromstring(xml_body)
    except ET.ParseError as err:
        raise BayrolProtocolError("Invalid alarm XML") from err
    active: dict[int, str] = {}
    for item in root.iter("item"):
        if item.attrib.get("active") != "1":
            continue
        try:
            alarm_id = int(item.attrib["id"])
        except (KeyError, ValueError):
            continue
        active[alarm_id] = item.attrib.get("label") or f"Alarm {alarm_id}"
    return active


def parse_canister_liters(xml_body: bytes | str) -> float | None:
    """Extract the computed remaining liters from a BAYROL XML label."""
    if isinstance(xml_body, bytes):
        text = xml_body.decode("utf-8", "replace")
    else:
        text = xml_body
    match = _LITER_RE.search(text)
    if match is None:
        return None
    return float(match.group(1).replace(",", "."))


def parse_wui_sid(html_body: bytes | str) -> str:
    """Extract the opaque local WUI session ID."""
    if isinstance(html_body, bytes):
        text = html_body.decode("utf-8", "replace")
    else:
        text = html_body
    match = _WUI_SID_RE.search(text)
    if match is None:
        raise BayrolProtocolError("WUI response contains no session ID")
    return match.group(1)


def parse_wui_access_code_field(html_body: bytes | str) -> str:
    """Extract the session-specific pump access-code input field."""
    if isinstance(html_body, bytes):
        text = html_body.decode("utf-8", "replace")
    else:
        text = html_body
    fields = set(_WUI_ACCESS_CODE_FIELD_RE.findall(text))
    if len(fields) != 1:
        raise BayrolProtocolError(
            "WUI pump access page contains no unique code field"
        )
    return fields.pop()


def parse_addon_led_running(raw_value: str) -> bool | None:
    """Map the PM5 add-on LED sprite index to an active state.

    Index 0 is the green/on frame and index 1 the dark/off frame. Yellow and
    red carry warning/error semantics and must not be misreported as off.
    """
    try:
        status = int(raw_value)
    except ValueError as err:
        raise BayrolProtocolError("Invalid WUI add-on LED status") from err
    if status == 0:
        return True
    if status == 1:
        return False
    if status in (2, 3):
        return None
    raise BayrolProtocolError("Unknown WUI add-on LED status")


def clean_wui_text(raw_value: str) -> str:
    """Convert a short WUI HTML label into plain text."""
    text = " ".join(
        html.unescape(re.sub(r"<[^>]+>", " ", raw_value)).split()
    )
    return re.sub(r"\s+\)", ")", re.sub(r"\(\s+", "(", text))


def parse_pump_operation(
    raw_value: str, pump_running: bool | None
) -> str:
    """Normalize the currently executed pump operation.

    The WUI label is localized and decorative. Keep the mapping deliberately
    conservative so an unfamiliar firmware label is visible as ``unknown``
    rather than being confused with a stopped pump.
    """
    text = clean_wui_text(raw_value)
    normalized = text.casefold()
    if pump_running is False or normalized.endswith("(aus)"):
        return "off"
    if "erhöht" in normalized or "erhoeht" in normalized:
        return "elevated"
    if "normal" in normalized:
        return "normal"
    if "eco" in normalized:
        return "eco"
    if "high" in normalized or "hoch" in normalized:
        return "high"
    if pump_running is True:
        return "active"
    return "unknown"


def parse_schedule_interval(
    raw_value: str, fallback_index: int
) -> dict[str, int | bool | str | None]:
    """Normalize one WUI schedule summary without discarding unknown forms."""
    raw = clean_wui_text(raw_value)
    match = _SCHEDULE_RE.match(raw)
    if match is None:
        return {
            "index": fallback_index,
            "enabled": None,
            "weekdays": None,
            "start": None,
            "end": None,
            "operation": "unknown",
            "raw": raw,
        }

    index = int(match.group("index"))
    body = match.group("body").strip()
    if body.casefold() in {"aus", "off"}:
        return {
            "index": index,
            "enabled": False,
            "weekdays": None,
            "start": None,
            "end": None,
            "operation": "off",
            "raw": raw,
        }

    active = _ACTIVE_SCHEDULE_RE.match(body)
    if active is None:
        return {
            "index": index,
            "enabled": None,
            "weekdays": None,
            "start": None,
            "end": None,
            "operation": "unknown",
            "raw": raw,
        }
    return {
        "index": index,
        "enabled": True,
        "weekdays": active.group("weekdays").strip(),
        "start": active.group("start"),
        "end": active.group("end"),
        "operation": parse_pump_operation(
            active.group("operation"), True
        ),
        "raw": raw,
    }


_WUI_SPAN_VALUE_RE = re.compile(
    r'''<span(?:\s[^>]*)?\sid=["']([0-9.]+\.value)["'][^>]*>([^<]*)</span>'''
)


def parse_wui_page_values(html_body: bytes | str) -> dict[str, str]:
    """Return the values a WUI page shows inline, keyed by their value key."""
    if isinstance(html_body, bytes):
        text = html_body.decode("utf-8", "replace")
    else:
        text = html_body
    return {
        key: value.strip() for key, value in _WUI_SPAN_VALUE_RE.findall(text)
    }
