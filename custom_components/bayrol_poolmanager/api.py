"""Read-only local client for the BAYROL PoolManager."""

from __future__ import annotations

import asyncio
import re
from contextlib import suppress
import logging
import struct
import time
from datetime import UTC, datetime

from aiohttp import ClientError, ClientSession

from .const import (
    ALARM_XML_ITEM,
    BACKWASH_CONFIRM_ATTEMPTS,
    BACKWASH_CONFIRM_INTERVAL_SECONDS,
    BACKWASH_FIELD_CYCLE,
    BACKWASH_FIELD_START,
    BACKWASH_FIELD_WEEKDAYS,
    CANISTER_XML_ITEMS,
    DEFAULT_TIMEOUT_SECONDS,
    MEASUREMENTS,
    PUMP_READBACK_ATTEMPTS,
    SCHEDULE_FIELD_END,
    SCHEDULE_FIELD_OPERATION,
    SCHEDULE_FIELD_START,
    SCHEDULE_FIELD_WEEKDAYS,
    SCHEDULE_READBACK_ATTEMPTS,
    SCHEDULE_SESSION_ATTEMPTS,
    SCHEDULE_SESSION_RETRY_DELAY_SECONDS,
    SCHEDULE_WUI_TIMEOUT_SECONDS,
    SIGNED_MEASUREMENTS,
    WUI_BACKWASH_CYCLE_VALUES,
    WUI_BACKWASH_LAST_KEY,
    WUI_BACKWASH_MODE_KEY,
    WUI_BACKWASH_NEXT_KEY,
    WUI_BACKWASH_SCHEDULE_EDITOR_COMMANDS,
    WUI_BACKWASH_SCHEDULE_FIELDS,
    WUI_BACKWASH_SCHEDULE_KEYS,
    WUI_BACKWASH_TIMER_PAGE_COMMAND,
    WUI_CLOCK_KEY,
    WUI_CLOCK_STALE_SECONDS,
    WUI_BACKWASH_MODES,
    WUI_BACKWASH_PAGE_COMMAND,
    WUI_BACKWASH_STATUS_KEY,
    WUI_BACKWASH_START_KEY,
    WUI_BACKWASH_START_VALUE,
    WUI_PUMP_ACTIVE_TEXT_KEY,
    WUI_PUMP_MODE_KEY,
    WUI_PUMP_MODE_VALUES,
    WUI_PUMP_MODES,
    WUI_PUMP_PAGE_COMMAND,
    WUI_PUMP_STATUS_KEY,
    WUI_READ_KEYS,
    WUI_SCHEDULE_DETAIL_KEYS,
    WUI_SCHEDULE_EDITOR_COMMANDS,
    WUI_SCHEDULE_FIELDS,
    WUI_SCHEDULE_OPERATION_VALUES,
    WUI_SESSION_MAX_AGE_SECONDS,
    WUI_SCHEDULE_KEYS,
    WUI_TRANSPORT_RETRY_DELAY_SECONDS,
    XML_PATH,
)
from .models import BayrolSnapshot, ScheduleInterval, WuiSnapshot
from .parser import (
    BayrolProtocolError,
    build_modbus_read_request,
    clean_wui_text,
    parse_alarm_overview,
    parse_addon_led_running,
    parse_canister_liters,
    parse_modbus_read_response,
    parse_pump_operation,
    parse_schedule_interval,
    parse_wui_access_code_field,
    parse_wui_page_values,
    parse_wui_sid,
)

_LOGGER = logging.getLogger(__name__)


class BayrolConnectionError(Exception):
    """Raised when the PoolManager cannot provide its primary data."""


class BayrolAuthenticationError(Exception):
    """Raised when the local WUI login cannot read its allowlisted data."""


class BayrolWriteError(Exception):
    """Raised when the guarded filter-pump mode write cannot be completed."""


class BayrolWriteVerificationError(BayrolWriteError):
    """Raised when the local read-back does not confirm a pump mode write."""


_WUI_ALLOWED_READ_KEYS = (
    frozenset(WUI_READ_KEYS)
    | WUI_SCHEDULE_DETAIL_KEYS
    | WUI_BACKWASH_SCHEDULE_KEYS
    | {WUI_CLOCK_KEY}
)
_WUI_SCHEDULE_WRITE_KEYS = WUI_SCHEDULE_DETAIL_KEYS | WUI_BACKWASH_SCHEDULE_KEYS
_BACKWASH_START_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_SCHEDULE_TIME_RE = re.compile(
    r"^(?P<hour>[01]\d|2[0-3]):(?P<minute>[0-5]\d)(?::(?P<second>[0-5]\d))?$"
)


def normalize_schedule_time(value: str) -> str:
    """Return a strict HH:MM:SS time or refuse the value."""
    match = _SCHEDULE_TIME_RE.match(str(value).strip())
    if match is None:
        raise ValueError("Refusing an invalid schedule time")
    return (
        f"{match.group('hour')}:{match.group('minute')}:"
        f"{match.group('second') or '00'}"
    )


class BayrolApi:
    """Async PoolManager API with one explicitly guarded write scope."""

    def __init__(
        self,
        session: ClientSession,
        host: str,
        port: int,
        unit_id: int,
        username: str | None = None,
        password: str | None = None,
        redox_enabled: bool = True,
        pump_control_enabled: bool = False,
        pump_access_code: str | None = None,
        backwash_control_enabled: bool = False,
        schedule_control_enabled: bool = False,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.session = session
        self.host = host
        self.port = port
        self.unit_id = unit_id
        self.username = username
        self.password = password
        self.redox_enabled = redox_enabled
        self.pump_control_enabled = pump_control_enabled
        self.pump_access_code = pump_access_code
        self.backwash_control_enabled = backwash_control_enabled
        self.schedule_control_enabled = schedule_control_enabled
        self.timeout = timeout
        self._transaction_id = 0
        self._wui_sid: str | None = None
        self._wui_lock = asyncio.Lock()
        self._pump_access_granted = False
        self._backwash_start_armed = False
        self._backwash_command_pending = False
        # Exactly one (key, value) pair that the next schedule write may send.
        self._schedule_write_armed: tuple[str, str] | None = None
        # Last values reported in the current WUI session (see
        # _async_wui_get_locked) and when that session was first used.
        self._wui_cache: dict[str, str] = {}
        self._wui_cache_sid: str | None = None
        self._wui_cache_since = 0.0
        self._wui_clock_seen: float | None = None
        # False once a fresh session answered completely but without the
        # clock; the liveness check then falls back to the session age.
        self._wui_clock_supported = True
        # Longer timeout for the WUI while a schedule action runs. Modbus and
        # XML reads keep using self.timeout.
        self._wui_timeout_override: float | None = None

    @property
    def _wui_timeout(self) -> float:
        """Return the timeout for one request to the local web interface."""
        return self._wui_timeout_override or self.timeout

    @property
    def configuration_url(self) -> str:
        """Return the local PoolManager web URL."""
        return f"http://{self.host}/"

    async def async_probe(self) -> None:
        """Verify that a known read-only register is available."""
        await self._async_read_registers((("ph", 4, 4001, 100.0),))

    async def async_probe_wui(self) -> None:
        """Verify credentials with one allowlisted WUI read."""
        if not self.username or self.password is None:
            raise BayrolAuthenticationError("WUI credentials are missing")
        values = await self._async_wui_get((WUI_PUMP_MODE_KEY,))
        if WUI_PUMP_MODE_KEY not in values:
            raise BayrolAuthenticationError(
                "WUI login returned no pump mode"
            )

    async def async_fetch_snapshot(self) -> BayrolSnapshot:
        """Read measurements, alarms, and canister estimates."""
        try:
            definitions = tuple(
                definition
                for definition in MEASUREMENTS
                if self.redox_enabled
                or definition[0] not in {"redox", "redox_setpoint"}
            )
            measurements = await self._async_read_registers(definitions)
            modbus_failure: Exception | None = None
        except (OSError, asyncio.TimeoutError, BayrolProtocolError) as err:
            # Alarms, canisters and the web interface are independent of
            # Modbus and are still read; only the measurements are missing.
            measurements = {}
            modbus_failure = err
            _LOGGER.debug("Modbus read failed: %s", err)

        xml_errors: list[str] = []
        active_alarms: dict[int, str] | None
        try:
            alarm_result = await self._async_fetch_xml(ALARM_XML_ITEM)
        except BayrolConnectionError as err:
            active_alarms = None
            xml_errors.append("alarm_overview")
            _LOGGER.debug("Alarm XML read failed: %s", err)
        else:
            try:
                active_alarms = parse_alarm_overview(alarm_result)
            except BayrolProtocolError as err:
                active_alarms = None
                xml_errors.append("alarm_overview")
                _LOGGER.debug("Alarm XML parse failed: %s", err)

        canisters: dict[str, float | None] = {}
        # The embedded PM5 HTTP server is intentionally queried serially. It
        # occasionally drops one of several concurrent XML requests.
        for key, item in CANISTER_XML_ITEMS.items():
            try:
                result = await self._async_fetch_xml(item)
            except BayrolConnectionError as err:
                canisters[key] = None
                xml_errors.append(key)
                _LOGGER.debug("%s XML read failed: %s", key, err)
            else:
                canisters[key] = parse_canister_liters(result)
                if canisters[key] is None:
                    xml_errors.append(key)

        wui: WuiSnapshot | None = None
        wui_error = False
        if self._wui_lock.locked():
            # A timer or backwash action holds the web interface. The
            # coordinator keeps the last confirmed state for this poll.
            pass
        elif self.username and self.password is not None:
            try:
                wui_values = await self._async_wui_get(WUI_READ_KEYS)
                wui = self._parse_wui_snapshot(wui_values)
            except (
                BayrolAuthenticationError,
                BayrolConnectionError,
                BayrolProtocolError,
            ) as err:
                wui_error = True
                _LOGGER.debug("WUI read failed: %s", err)

        if modbus_failure is not None and active_alarms is None and wui is None:
            # Nothing at all answered: the device is unreachable.
            raise BayrolConnectionError(
                f"Cannot read any data from {self.host}"
            ) from modbus_failure
        return BayrolSnapshot(
            measurements=measurements,
            active_alarms=active_alarms,
            canisters=canisters,
            wui=wui,
            updated_at=datetime.now(UTC),
            modbus_error=modbus_failure is not None,
            xml_errors=tuple(xml_errors),
            wui_error=wui_error,
        )

    async def _async_read_registers(
        self,
        definitions: tuple[tuple[str, int, int, float], ...],
    ) -> dict[str, float]:
        reader: asyncio.StreamReader
        writer: asyncio.StreamWriter
        async with asyncio.timeout(self.timeout):
            reader, writer = await asyncio.open_connection(
                self.host, self.port
            )
            try:
                values: dict[str, float] = {}
                for key, function_code, address, divisor in definitions:
                    self._transaction_id = (self._transaction_id + 1) & 0xFFFF
                    request = build_modbus_read_request(
                        self._transaction_id,
                        self.unit_id,
                        function_code,
                        address,
                    )
                    writer.write(request)
                    await writer.drain()
                    header = await reader.readexactly(7)
                    length = struct.unpack(">H", header[4:6])[0]
                    if length < 2 or length > 254:
                        raise BayrolProtocolError(
                            "Invalid Modbus payload length"
                        )
                    body = await reader.readexactly(length - 1)
                    raw = parse_modbus_read_response(
                        header + body,
                        expected_transaction_id=self._transaction_id,
                        expected_unit_id=self.unit_id,
                        expected_function_code=function_code,
                    )
                    if key in SIGNED_MEASUREMENTS and raw >= 0x8000:
                        raw -= 0x10000
                    values[key] = raw / divisor
                return values
            finally:
                writer.close()
                with suppress(OSError):
                    await writer.wait_closed()

    async def _async_fetch_xml(self, item: str) -> bytes:
        last_error: BaseException | None = None
        for attempt in range(2):
            try:
                async with asyncio.timeout(self.timeout):
                    async with self.session.get(
                        f"http://{self.host}{XML_PATH}",
                        params={"xmlitem": item},
                    ) as response:
                        response.raise_for_status()
                        return await response.read()
            except (ClientError, OSError, asyncio.TimeoutError) as err:
                last_error = err
                if attempt == 0:
                    # The embedded PM5 web server drops an XML request when
                    # another poller hits it at the same instant.
                    await asyncio.sleep(0.75)
        raise BayrolConnectionError(
            f"Cannot read XML item {item} from {self.host}"
        ) from last_error

    async def _async_wui_get(
        self, keys: tuple[str, ...]
    ) -> dict[str, str]:
        """Read a fixed set of WUI values."""
        if not set(keys).issubset(_WUI_ALLOWED_READ_KEYS):
            raise ValueError("Refusing a WUI key outside the read allowlist")
        async with self._wui_lock:
            return await self._async_wui_get_locked(keys)

    async def _async_wui_get_locked(
        self, keys: tuple[str, ...]
    ) -> dict[str, str]:
        """Read allowlisted values while the WUI operation lock is held."""
        last_connection_error: BayrolConnectionError | None = None
        for attempt in range(2):
            try:
                if (
                    self._wui_sid is not None
                    and self._wui_cache_sid == self._wui_sid
                    and time.monotonic() - self._wui_cache_since
                    > WUI_SESSION_MAX_AGE_SECONDS
                ):
                    # The device answers an expired session like an idle
                    # one, so a session is renewed after a bounded time.
                    self._wui_sid = None
                    self._pump_access_granted = False
                if self._wui_sid is None:
                    await self._async_wui_login()
                if self._wui_cache_sid != self._wui_sid:
                    self._wui_cache = {}
                    self._wui_cache_sid = self._wui_sid
                    self._wui_cache_since = time.monotonic()
                    self._wui_clock_seen = None
                response = await self._async_wui_post(
                    {"get": [*keys, WUI_CLOCK_KEY]}
                )
            except BayrolConnectionError as err:
                last_connection_error = err
                self._wui_sid = None
                self._pump_access_granted = False
                if attempt == 0:
                    await asyncio.sleep(
                        WUI_TRANSPORT_RETRY_DELAY_SECONDS
                    )
                    continue
                raise
            data = response.get("data")
            if isinstance(data, dict):
                # Within one session the device reports a value once and
                # afterwards only when it changes. Missing keys therefore
                # mean "unchanged", and the last reported value stands.
                self._wui_cache.update(
                    {key: str(value) for key, value in data.items()}
                )
                if WUI_CLOCK_KEY in data:
                    self._wui_clock_seen = time.monotonic()
            # The clock changes every minute. An answer without it after
            # that time is not a credible "nothing changed".
            complete = all(key in self._wui_cache for key in keys)
            if (
                complete
                and self._wui_clock_seen is None
                and isinstance(data, dict)
                and all(key in data for key in keys)
            ):
                # A brand-new session delivered everything except the
                # clock: this device does not report it. Do not turn that
                # into a permanent outage.
                self._wui_clock_supported = False
            alive = not self._wui_clock_supported or (
                self._wui_clock_seen is not None
                and time.monotonic() - self._wui_clock_seen
                <= WUI_CLOCK_STALE_SECONDS
            )
            if alive and complete:
                return {key: self._wui_cache[key] for key in keys}
            self._wui_sid = None
            self._pump_access_granted = False
            if attempt == 0:
                continue
        if last_connection_error is not None:
            raise last_connection_error
        raise BayrolAuthenticationError(
            "WUI did not return all requested read-only values"
        )

    async def async_set_pump_mode(self, mode: str) -> str:
        """Set exactly one allowlisted pump mode and verify it locally.

        The device write itself is attempted exactly once. A transport error
        or an inconclusive response is never followed by an automatic retry.
        """
        if not self.pump_control_enabled:
            raise BayrolWriteError("Filter-pump control is disabled")
        if not self.pump_access_code:
            raise BayrolAuthenticationError(
                "Filter-pump access code is missing"
            )
        try:
            raw_value = WUI_PUMP_MODE_VALUES[mode]
        except KeyError as err:
            raise ValueError("Refusing an unknown filter-pump mode") from err

        async with self._wui_lock:
            # Confirm a valid user session before entering the write phase.
            await self._async_wui_get_locked((WUI_PUMP_MODE_KEY,))
            await self._async_ensure_pump_access_locked()
            write_error: Exception | None = None
            try:
                await self._async_wui_post(
                    {"set": {WUI_PUMP_MODE_KEY: raw_value}}
                )
            except (BayrolConnectionError, BayrolProtocolError) as err:
                # Never repeat the write. A lost HTTP response does not prove
                # that the device ignored the command, so read back only.
                write_error = err

            readback_error: Exception | None = None
            readback: dict[str, str] | None = None
            for attempt in range(PUMP_READBACK_ATTEMPTS):
                if attempt:
                    await asyncio.sleep(
                        WUI_TRANSPORT_RETRY_DELAY_SECONDS
                    )
                try:
                    readback = await self._async_wui_get_locked(
                        (WUI_PUMP_MODE_KEY,)
                    )
                except (
                    BayrolAuthenticationError,
                    BayrolConnectionError,
                    BayrolProtocolError,
                ) as err:
                    readback_error = err
                    continue
                if readback[WUI_PUMP_MODE_KEY] == raw_value:
                    return WUI_PUMP_MODES[raw_value]

            if readback is None:
                raise BayrolWriteVerificationError(
                    "Filter-pump mode read-back failed"
                ) from readback_error
            if write_error is not None:
                raise BayrolWriteError(
                    "Filter-pump write response was lost and read-back "
                    "did not confirm the requested mode"
                ) from write_error
            else:
                raise BayrolWriteVerificationError(
                    "Filter-pump mode read-back did not match"
                )

    async def async_set_schedule_interval(
        self,
        index: int,
        *,
        weekdays_mask: int,
        start: str,
        end: str,
        operation: str,
    ) -> dict[str, str]:
        """Program one timer interval and verify every field locally.

        Only fields that differ from the device are written. Each write is
        attempted exactly once and confirmed by reading the field back; a
        failed confirmation stops the sequence without any retry.
        """
        if not self.schedule_control_enabled:
            raise BayrolWriteError("Filter-schedule control is disabled")
        if not self.pump_access_code:
            raise BayrolAuthenticationError(
                "Filter-pump access code is missing"
            )
        try:
            fields = WUI_SCHEDULE_FIELDS[index]
        except KeyError as err:
            raise ValueError("Refusing an unknown schedule interval") from err
        if (
            isinstance(weekdays_mask, bool)
            or not isinstance(weekdays_mask, int)
            or not 0 <= weekdays_mask <= 127
        ):
            raise ValueError("Refusing an invalid weekday selection")
        try:
            operation_raw = WUI_SCHEDULE_OPERATION_VALUES[operation]
        except KeyError as err:
            raise ValueError("Refusing an unknown schedule operation") from err
        desired = {
            SCHEDULE_FIELD_OPERATION: operation_raw,
            SCHEDULE_FIELD_START: normalize_schedule_time(start),
            SCHEDULE_FIELD_END: normalize_schedule_time(end),
            SCHEDULE_FIELD_WEEKDAYS: str(weekdays_mask),
        }
        if weekdays_mask:
            if operation == "off":
                raise ValueError(
                    "Refusing an active interval that switches the pump off; "
                    "clear the weekdays to disable an interval"
                )
            # How the device treats empty or overnight windows is unverified.
            if desired[SCHEDULE_FIELD_START] >= desired[SCHEDULE_FIELD_END]:
                raise ValueError(
                    "Refusing an interval whose end is not after its start"
                )
        order = (
            SCHEDULE_FIELD_OPERATION,
            SCHEDULE_FIELD_START,
            SCHEDULE_FIELD_END,
            SCHEDULE_FIELD_WEEKDAYS,
        )
        keys = tuple(fields[name][0] for name in order)
        weekdays_key = fields[SCHEDULE_FIELD_WEEKDAYS][0]

        async with self._wui_lock:
            self._wui_timeout_override = max(
                self.timeout, SCHEDULE_WUI_TIMEOUT_SECONDS
            )
            try:
                # Unlock the pump pages first: the interval detail fields are
                # only readable behind that access.
                await self._async_open_schedule_session_locked()
                current = await self._async_wui_read_details_locked(keys)
                # An interval is only reprogrammed while it is switched off: the
                # weekdays are cleared first and the requested days written
                # last, so a half-written interval is never active.
                steps: list[tuple[str, str]] = []
                detail_changes = [
                    name
                    for name in order[:3]
                    if current[fields[name][0]] != desired[name]
                ]
                assumed_weekdays = current[weekdays_key]
                if detail_changes and assumed_weekdays != "0":
                    steps.append((SCHEDULE_FIELD_WEEKDAYS, "0"))
                    assumed_weekdays = "0"
                steps.extend((name, desired[name]) for name in detail_changes)
                if assumed_weekdays != desired[SCHEDULE_FIELD_WEEKDAYS]:
                    steps.append(
                        (SCHEDULE_FIELD_WEEKDAYS, desired[SCHEDULE_FIELD_WEEKDAYS])
                    )
                cleared_for_reprogramming = False
                for name, wanted in steps:
                    value_key, editor_command = fields[name]
                    try:
                        if (
                            name == SCHEDULE_FIELD_WEEKDAYS
                            and wanted == "0"
                            and desired[SCHEDULE_FIELD_WEEKDAYS] != "0"
                        ):
                            # From here on the interval may be off even
                            # if this step's confirmation fails.
                            cleared_for_reprogramming = True
                        # A read-back may have renewed the session, which
                        # drops the pump-page access; this is a no-op while
                        # it is still held.
                        await self._async_ensure_pump_access_locked()
                        # Mirror the local web interface: open the editor
                        # page of the field first, then send its value.
                        await self._async_wui_command_page(editor_command)
                        write_error: Exception | None = None
                        self._schedule_write_armed = (value_key, wanted)
                        try:
                            await self._async_wui_post(
                                {"set": {value_key: wanted}}
                            )
                        except (
                            BayrolConnectionError,
                            BayrolProtocolError,
                        ) as err:
                            # Never repeat the write; confirm by read-back.
                            write_error = err
                        finally:
                            self._schedule_write_armed = None
                        await self._async_confirm_schedule_field_locked(
                            value_key, wanted, write_error
                        )
                    except (
                        BayrolAuthenticationError,
                        BayrolConnectionError,
                        BayrolProtocolError,
                        BayrolWriteError,
                        ValueError,
                    ) as err:
                        if cleared_for_reprogramming:
                            raise BayrolWriteError(
                                f"Timer interval {index} was switched off "
                                "for reprogramming and could not be "
                                "completed; it is or may be off now and "
                                "must be set again"
                            ) from err
                        raise
                confirmed = await self._async_wui_read_details_locked(keys)
            finally:
                self._wui_timeout_override = None
        if any(
            confirmed[fields[name][0]] != desired[name] for name in order
        ):
            raise BayrolWriteVerificationError(
                "Filter-schedule read-back did not match"
            )
        return {name: confirmed[fields[name][0]] for name in order}

    async def async_get_backwash_schedule(self) -> dict[str, str]:
        """Read the timer of the automatic backwash without changing it."""
        if not self.schedule_control_enabled:
            raise BayrolWriteError("Schedule control is disabled")
        if not self.pump_access_code:
            raise BayrolAuthenticationError(
                "Filter-pump access code is missing"
            )
        async with self._wui_lock:
            self._wui_timeout_override = max(
                self.timeout, SCHEDULE_WUI_TIMEOUT_SECONDS
            )
            try:
                await self._async_open_schedule_session_locked()
                return await self._async_read_backwash_schedule_locked()
            finally:
                self._wui_timeout_override = None

    async def async_set_backwash_schedule(
        self,
        *,
        cycle: str,
        weekdays_mask: int,
        start: str,
    ) -> dict[str, str]:
        """Program the backwash timer and verify every field locally.

        Only fields that differ from the device are written, each exactly
        once and confirmed by reading it back. Duration, mode and the
        backwash program itself are never touched.
        """
        if not self.schedule_control_enabled:
            raise BayrolWriteError("Schedule control is disabled")
        if not self.pump_access_code:
            raise BayrolAuthenticationError(
                "Filter-pump access code is missing"
            )
        try:
            cycle_raw = WUI_BACKWASH_CYCLE_VALUES[cycle]
        except KeyError as err:
            raise ValueError("Refusing an unknown backwash cycle") from err
        if (
            isinstance(weekdays_mask, bool)
            or not isinstance(weekdays_mask, int)
            or not 1 <= weekdays_mask <= 127
        ):
            raise ValueError("Refusing an invalid weekday selection")
        start_text = str(start).strip()[:5]
        if _BACKWASH_START_RE.match(start_text) is None or str(
            start
        ).strip() not in {start_text, f"{start_text}:00"}:
            raise ValueError("Refusing an invalid backwash start time")
        desired = {
            BACKWASH_FIELD_WEEKDAYS: str(weekdays_mask),
            BACKWASH_FIELD_START: start_text,
            BACKWASH_FIELD_CYCLE: cycle_raw,
        }

        async with self._wui_lock:
            self._wui_timeout_override = max(
                self.timeout, SCHEDULE_WUI_TIMEOUT_SECONDS
            )
            try:
                await self._async_open_schedule_session_locked()
                current = await self._async_read_backwash_schedule_locked()
                for name, wanted in desired.items():
                    if current[name] == wanted:
                        continue
                    value_key, editor_command = WUI_BACKWASH_SCHEDULE_FIELDS[
                        name
                    ]
                    await self._async_unlock_backwash_editor_locked(
                        editor_command
                    )
                    write_error: Exception | None = None
                    self._schedule_write_armed = (value_key, wanted)
                    try:
                        await self._async_wui_post(
                            {"set": {value_key: wanted}}
                        )
                    except (
                        BayrolConnectionError,
                        BayrolProtocolError,
                    ) as err:
                        # Never repeat the write; confirm by read-back only.
                        write_error = err
                    finally:
                        self._schedule_write_armed = None
                    await self._async_confirm_backwash_field_locked(
                        name, wanted, write_error
                    )
                confirmed = await self._async_read_backwash_schedule_locked()
            finally:
                self._wui_timeout_override = None
        if any(confirmed[name] != wanted for name, wanted in desired.items()):
            raise BayrolWriteVerificationError(
                "Backwash-schedule read-back did not match"
            )
        return confirmed

    async def _async_unlock_backwash_editor_locked(self, command: str) -> str:
        """Open one backwash-timer editor, entering the access code if asked."""
        if command not in WUI_BACKWASH_SCHEDULE_EDITOR_COMMANDS:
            raise ValueError("Refusing a WUI page outside the allowlist")
        value_key = next(
            key
            for key, editor in WUI_BACKWASH_SCHEDULE_FIELDS.values()
            if editor == command
        )
        page = await self._async_wui_command_page(command)
        if value_key in page:
            return page
        field = parse_wui_access_code_field(page)
        await self._async_wui_post({"set": {field: self.pump_access_code}})
        page = await self._async_wui_command_page(command)
        if value_key not in page:
            raise BayrolAuthenticationError(
                "Access code was not accepted for the backwash timer"
            )
        return page

    async def _async_read_backwash_schedule_locked(self) -> dict[str, str]:
        """Read the three timer fields plus the last and next backwash date.

        The timer page is reloaded first: it shows the dates inline and makes
        the device report all field values again.
        """
        # The enum fields are only readable once their editor was unlocked.
        await self._async_unlock_backwash_editor_locked(
            WUI_BACKWASH_SCHEDULE_FIELDS[BACKWASH_FIELD_CYCLE][1]
        )
        page = await self._async_wui_command_page(
            WUI_BACKWASH_TIMER_PAGE_COMMAND
        )
        shown = parse_wui_page_values(page)
        keys = [key for key, _editor in WUI_BACKWASH_SCHEDULE_FIELDS.values()]
        response = await self._async_wui_post({"get": keys})
        data = response.get("data")
        if not isinstance(data, dict) or not all(key in data for key in keys):
            raise BayrolProtocolError(
                "WUI did not return all backwash-timer fields"
            )
        result = {
            name: str(data[key])
            for name, (key, _editor) in WUI_BACKWASH_SCHEDULE_FIELDS.items()
        }
        result[BACKWASH_FIELD_START] = result[BACKWASH_FIELD_START][:5]
        result["last_backwash"] = shown.get(WUI_BACKWASH_LAST_KEY, "")
        result["next_backwash"] = shown.get(WUI_BACKWASH_NEXT_KEY, "")
        return result

    async def _async_confirm_backwash_field_locked(
        self, name: str, wanted: str, write_error: Exception | None
    ) -> None:
        """Confirm one backwash-timer field by reading, never by rewriting."""
        readback_error: Exception | None = None
        readback: dict[str, str] | None = None
        for attempt in range(SCHEDULE_READBACK_ATTEMPTS):
            if attempt:
                await asyncio.sleep(WUI_TRANSPORT_RETRY_DELAY_SECONDS)
            try:
                readback = await self._async_read_backwash_schedule_locked()
            except (
                BayrolAuthenticationError,
                BayrolConnectionError,
                BayrolProtocolError,
            ) as err:
                readback_error = err
                continue
            if readback[name] == wanted:
                return
        if readback is None:
            raise BayrolWriteVerificationError(
                "Backwash-schedule read-back failed"
            ) from readback_error
        if write_error is not None:
            raise BayrolWriteError(
                "Backwash-schedule write response was lost and read-back "
                "did not confirm the requested value"
            ) from write_error
        raise BayrolWriteVerificationError(
            "Backwash-schedule read-back did not match"
        )

    async def _async_open_schedule_session_locked(self) -> None:
        """Reach an authenticated session with pump-page access.

        Nothing is written to the device configuration here, so transport
        errors of the slow embedded web server are retried.
        """
        last_error: Exception | None = None
        for attempt in range(SCHEDULE_SESSION_ATTEMPTS):
            if attempt:
                await asyncio.sleep(SCHEDULE_SESSION_RETRY_DELAY_SECONDS)
            try:
                if self._wui_sid is None:
                    await self._async_wui_login()
                # The page itself tells whether the session is still valid,
                # so the access flag is re-derived instead of trusted.
                self._pump_access_granted = False
                await self._async_ensure_pump_access_once_locked()
                return
            except (
                BayrolAuthenticationError,
                BayrolConnectionError,
                BayrolProtocolError,
            ) as err:
                last_error = err
                self._wui_sid = None
                self._pump_access_granted = False
        raise BayrolConnectionError(
            "Cannot reach the pump pages of the local WUI"
        ) from last_error

    async def _async_wui_read_details_locked(
        self, keys: tuple[str, ...]
    ) -> dict[str, str]:
        """Read interval detail fields completely, without a new login.

        Within one page the device reports a value only once and afterwards
        only when it changes. Loading a page resets that, so the pump page is
        reopened before every read; this also proves that the pump-page
        access is still held. A new login would drop that access, so an
        incomplete answer is an error here and never triggers one.
        """
        if not set(keys).issubset(WUI_SCHEDULE_DETAIL_KEYS):
            raise ValueError("Refusing a WUI key outside the read allowlist")
        page = await self._async_wui_command_page(WUI_PUMP_PAGE_COMMAND)
        if WUI_PUMP_MODE_KEY not in page:
            self._pump_access_granted = False
            await self._async_ensure_pump_access_locked()
        response = await self._async_wui_post({"get": list(keys)})
        data = response.get("data")
        if not isinstance(data, dict) or not all(key in data for key in keys):
            raise BayrolProtocolError(
                "WUI did not return all requested schedule fields"
            )
        return {key: str(data[key]) for key in keys}

    async def _async_confirm_schedule_field_locked(
        self,
        value_key: str,
        wanted: str,
        write_error: Exception | None,
    ) -> None:
        """Confirm one schedule field by reading it back, never by rewriting."""
        readback_error: Exception | None = None
        readback: dict[str, str] | None = None
        for attempt in range(SCHEDULE_READBACK_ATTEMPTS):
            if attempt:
                await asyncio.sleep(WUI_TRANSPORT_RETRY_DELAY_SECONDS)
            try:
                readback = await self._async_wui_read_details_locked(
                    (value_key,)
                )
            except (
                BayrolAuthenticationError,
                BayrolConnectionError,
                BayrolProtocolError,
            ) as err:
                readback_error = err
                continue
            if readback[value_key] == wanted:
                return
        if readback is None:
            raise BayrolWriteVerificationError(
                "Filter-schedule read-back failed"
            ) from readback_error
        if write_error is not None:
            raise BayrolWriteError(
                "Filter-schedule write response was lost and read-back "
                "did not confirm the requested value"
            ) from write_error
        raise BayrolWriteVerificationError(
            "Filter-schedule read-back did not match"
        )

    async def async_start_backwash(self) -> bool:
        """Start the built-in backwash program once and confirm activity.

        The start write is attempted exactly once. All subsequent operations
        are read-only; neither a retry, duration write, nor stop command exists.
        """
        if not self.backwash_control_enabled:
            raise BayrolWriteError("Backwash start control is disabled")
        if self._backwash_command_pending:
            raise BayrolWriteError(
                "Backwash start confirmation is already pending"
            )

        keys = (
            WUI_BACKWASH_MODE_KEY,
            WUI_BACKWASH_STATUS_KEY,
            WUI_PUMP_STATUS_KEY,
            WUI_PUMP_ACTIVE_TEXT_KEY,
        )
        elevated_before = False
        self._backwash_command_pending = True
        write_error: Exception | None = None
        try:
            async with self._wui_lock:
                current = await self._async_wui_get_locked(keys)
                if current[WUI_BACKWASH_MODE_KEY] != "1":
                    raise BayrolWriteError(
                        "Backwash mode is not automatic"
                    )
                if parse_addon_led_running(
                    current[WUI_BACKWASH_STATUS_KEY]
                ) is not False:
                    raise BayrolWriteError(
                        "Backwash state is not confirmed idle"
                    )
                if parse_addon_led_running(
                    current[WUI_PUMP_STATUS_KEY]
                ) is not True:
                    raise BayrolWriteError(
                        "Filter pump is not confirmed running"
                    )

                # A pump that already runs at increased power (timer
                # interval) proves nothing about a started backwash.
                elevated_before = (
                    parse_pump_operation(
                        current.get(WUI_PUMP_ACTIVE_TEXT_KEY, ""), True
                    )
                    == "elevated"
                )

                # The PM5 exposes function writes only after their owning
                # page has been opened in the same authenticated session.
                await self._async_ensure_backwash_page_locked()

                self._backwash_start_armed = True
                try:
                    await self._async_wui_post(
                        {
                            "set": {
                                WUI_BACKWASH_START_KEY:
                                    WUI_BACKWASH_START_VALUE
                            }
                        }
                    )
                except (BayrolConnectionError, BayrolProtocolError) as err:
                    # Never repeat the start. Confirm actual state below.
                    write_error = err
                finally:
                    self._backwash_start_armed = False

            for attempt in range(BACKWASH_CONFIRM_ATTEMPTS):
                if attempt:
                    await asyncio.sleep(
                        BACKWASH_CONFIRM_INTERVAL_SECONDS
                    )
                try:
                    # Acquire the WUI lock per read so regular coordinator
                    # polls can publish the real transition while pending.
                    readback = await self._async_wui_get(
                        (
                            WUI_BACKWASH_STATUS_KEY,
                            WUI_PUMP_STATUS_KEY,
                            WUI_PUMP_ACTIVE_TEXT_KEY,
                        )
                    )
                except (
                    BayrolAuthenticationError,
                    BayrolConnectionError,
                    BayrolProtocolError,
                ):
                    continue
                if parse_addon_led_running(
                    readback[WUI_BACKWASH_STATUS_KEY]
                ) is True or (
                    not elevated_before
                    and parse_pump_operation(
                        readback.get(WUI_PUMP_ACTIVE_TEXT_KEY, ""),
                        parse_addon_led_running(
                            readback.get(WUI_PUMP_STATUS_KEY, "")
                        ),
                    )
                    == "elevated"
                ):
                    return True

            if write_error is not None:
                raise BayrolWriteError(
                    "Backwash write response was lost and read-back did not "
                    "confirm the start"
                ) from write_error
            raise BayrolWriteVerificationError(
                "Backwash start was not confirmed by the device"
            )
        finally:
            self._backwash_command_pending = False

    async def _async_ensure_pump_access_locked(self) -> None:
        """Grant pump-page access once for the current WUI session."""
        for attempt in range(2):
            try:
                await self._async_ensure_pump_access_once_locked()
                return
            except (
                BayrolAuthenticationError,
                BayrolConnectionError,
                BayrolProtocolError,
            ):
                # Also covers a session the device dropped silently: the
                # page then shows the login instead of the code field.
                self._wui_sid = None
                self._pump_access_granted = False
                if attempt:
                    raise
                await asyncio.sleep(WUI_TRANSPORT_RETRY_DELAY_SECONDS)
                await self._async_wui_get_locked((WUI_PUMP_MODE_KEY,))

    async def _async_ensure_pump_access_once_locked(self) -> None:
        """Perform one pump-page access attempt while holding the lock."""
        if self._pump_access_granted:
            return
        page = await self._async_wui_command_page(WUI_PUMP_PAGE_COMMAND)
        if WUI_PUMP_MODE_KEY in page:
            self._pump_access_granted = True
            return
        field = parse_wui_access_code_field(page)
        await self._async_wui_post({"set": {field: self.pump_access_code}})
        page = await self._async_wui_command_page(WUI_PUMP_PAGE_COMMAND)
        if WUI_PUMP_MODE_KEY not in page:
            raise BayrolAuthenticationError(
                "Filter-pump access code was not accepted"
            )
        self._pump_access_granted = True

    async def _async_ensure_backwash_page_locked(self) -> None:
        """Open and verify the read-only backwash page before its function."""
        for attempt in range(2):
            try:
                page = await self._async_wui_command_page(
                    WUI_BACKWASH_PAGE_COMMAND
                )
            except BayrolConnectionError:
                self._wui_sid = None
                self._pump_access_granted = False
                if attempt:
                    raise
                await asyncio.sleep(WUI_TRANSPORT_RETRY_DELAY_SECONDS)
                await self._async_wui_get_locked(
                    (
                        WUI_BACKWASH_MODE_KEY,
                        WUI_BACKWASH_STATUS_KEY,
                        WUI_PUMP_STATUS_KEY,
                    )
                )
                continue
            if (
                WUI_BACKWASH_START_KEY not in page
                or WUI_BACKWASH_MODE_KEY not in page
            ):
                # A silently dropped session shows the login page here.
                self._wui_sid = None
                self._pump_access_granted = False
                if attempt == 0:
                    await self._async_wui_get_locked(
                        (
                            WUI_BACKWASH_MODE_KEY,
                            WUI_BACKWASH_STATUS_KEY,
                            WUI_PUMP_STATUS_KEY,
                        )
                    )
                    continue
                raise BayrolAuthenticationError(
                    "Backwash page does not expose the start function"
                )
            return

    async def _async_wui_command_page(self, command: str) -> str:
        """Open only one allowlisted local control page."""
        if command not in {
            WUI_PUMP_PAGE_COMMAND,
            WUI_BACKWASH_PAGE_COMMAND,
        } and not (
            self.schedule_control_enabled
            and (
                command in WUI_SCHEDULE_EDITOR_COMMANDS
                or command in WUI_BACKWASH_SCHEDULE_EDITOR_COMMANDS
                or command == WUI_BACKWASH_TIMER_PAGE_COMMAND
            )
        ):
            raise ValueError("Refusing a WUI page outside the allowlist")
        if self._wui_sid is None:
            raise BayrolAuthenticationError("WUI session is missing")
        try:
            async with asyncio.timeout(self._wui_timeout):
                async with self.session.get(
                    f"http://{self.host}{XML_PATH}",
                    params={"sid": self._wui_sid, "cmd": command},
                ) as response:
                    response.raise_for_status()
                    page = await response.text()
        except (ClientError, OSError, asyncio.TimeoutError) as err:
            raise BayrolConnectionError(
                "Cannot open the allowlisted local control page"
            ) from err
        return page

    async def _async_wui_login(self) -> None:
        """Create a WUI session and authenticate the configured user."""
        if not self.username or self.password is None:
            raise BayrolAuthenticationError("WUI credentials are missing")
        try:
            async with asyncio.timeout(self._wui_timeout):
                async with self.session.get(
                    f"http://{self.host}{XML_PATH}",
                    params={"agent": "pc"},
                ) as response:
                    response.raise_for_status()
                    sid = parse_wui_sid(await response.read())
        except (ClientError, OSError, asyncio.TimeoutError) as err:
            raise BayrolConnectionError(
                f"Cannot open WUI session on {self.host}"
            ) from err

        self._wui_sid = sid
        self._pump_access_granted = False
        # These two keys are authentication input fields, not PoolManager
        # configuration values. No other "set" payload exists in this client.
        await self._async_wui_post(
            {
                "set": {
                    "9.17401.user": self.username,
                    "9.17401.pass": self.password,
                }
            }
        )

    async def _async_wui_post(
        self, payload: dict[str, object]
    ) -> dict[str, object]:
        """POST WUI JSON after enforcing the exact operation allowlist."""
        if set(payload) == {"set"}:
            values = payload["set"]
            if not isinstance(values, dict) or not all(
                isinstance(key, str) for key in values
            ):
                raise ValueError("Refusing an invalid WUI set")
            auth_values = {
                "9.17401.user": self.username,
                "9.17401.pass": self.password,
            }
            is_auth = values == auth_values
            is_access_code = (
                len(values) == 1
                and (
                    self.pump_control_enabled
                    or self.schedule_control_enabled
                )
                and bool(self.pump_access_code)
                and next(iter(values)).startswith("42.")
                and next(iter(values)).endswith(".code")
                and next(iter(values))[3:-5].isascii()
                and next(iter(values))[3:-5].isdigit()
                and next(iter(values.values())) == self.pump_access_code
            )
            is_pump_mode = (
                values.keys() == {WUI_PUMP_MODE_KEY}
                and self.pump_control_enabled
                and self._pump_access_granted
                and values[WUI_PUMP_MODE_KEY]
                in WUI_PUMP_MODE_VALUES.values()
            )
            is_backwash_start = (
                values
                == {WUI_BACKWASH_START_KEY: WUI_BACKWASH_START_VALUE}
                and self.backwash_control_enabled
                and self._backwash_start_armed
            )
            is_schedule_field = (
                len(values) == 1
                and self.schedule_control_enabled
                and self._pump_access_granted
                and self._schedule_write_armed is not None
                and next(iter(values.items())) == self._schedule_write_armed
                and self._schedule_write_armed[0] in _WUI_SCHEDULE_WRITE_KEYS
            )
            if not (
                is_auth
                or is_access_code
                or is_pump_mode
                or is_backwash_start
                or is_schedule_field
            ):
                raise ValueError("Refusing a WUI set outside the allowlist")
        elif set(payload) == {"get"}:
            values = payload["get"]
            if (
                not isinstance(values, list)
                or not all(isinstance(key, str) for key in values)
                or not set(values).issubset(_WUI_ALLOWED_READ_KEYS)
            ):
                raise ValueError("Refusing a WUI key outside the read allowlist")
        else:
            raise ValueError("Refusing unsupported WUI payload")

        if self._wui_sid is None:
            raise BayrolAuthenticationError("WUI session is missing")
        try:
            async with asyncio.timeout(self._wui_timeout):
                async with self.session.post(
                    f"http://{self.host}{XML_PATH}",
                    params={"sid": self._wui_sid},
                    json=payload,
                ) as response:
                    response.raise_for_status()
                    result = await response.json(content_type=None)
        except (ClientError, OSError, asyncio.TimeoutError, ValueError) as err:
            raise BayrolConnectionError(
                f"Cannot communicate with local WUI on {self.host}"
            ) from err
        if not isinstance(result, dict):
            raise BayrolProtocolError("WUI returned no JSON object")
        return result

    @staticmethod
    def _parse_wui_snapshot(values: dict[str, str]) -> WuiSnapshot:
        """Normalize the allowlisted WUI values."""
        pump_raw = values[WUI_PUMP_MODE_KEY]
        backwash_raw = values[WUI_BACKWASH_MODE_KEY]
        try:
            pump_mode = WUI_PUMP_MODES[pump_raw]
            backwash_mode = WUI_BACKWASH_MODES[backwash_raw]
        except KeyError as err:
            raise BayrolProtocolError(
                f"Unknown WUI enum value for {err.args[0]}"
            ) from err
        pump_running = parse_addon_led_running(
            values[WUI_PUMP_STATUS_KEY]
        )
        pump_active_text = clean_wui_text(
            values[WUI_PUMP_ACTIVE_TEXT_KEY]
        )
        schedules = []
        for index, key in enumerate(WUI_SCHEDULE_KEYS, start=1):
            parsed = parse_schedule_interval(values[key], index)
            schedules.append(ScheduleInterval(**parsed))
        return WuiSnapshot(
            pump_mode=pump_mode,
            backwash_mode=backwash_mode,
            pump_running=pump_running,
            pump_operation=parse_pump_operation(
                pump_active_text, pump_running
            ),
            pump_active_text=pump_active_text,
            backwash_running=parse_addon_led_running(
                values[WUI_BACKWASH_STATUS_KEY]
            ),
            schedules=tuple(schedules),
        )
