"""Update coordinator for BAYROL PoolManager."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
import logging
from zoneinfo import ZoneInfo

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.helpers.storage import Store

from .api import (
    BayrolApi,
    BayrolAuthenticationError,
    BayrolConnectionError,
    BayrolWriteError,
)
from .const import (
    CONF_BACKWASH_CONTROL_ENABLED,
    CONF_PUMP_CONTROL_ENABLED,
    CONF_SCAN_INTERVAL,
    CONF_SCHEDULE_CONTROL_ENABLED,
    DEFAULT_BACKWASH_CONTROL_ENABLED,
    DEFAULT_PUMP_CONTROL_ENABLED,
    DEFAULT_SCAN_INTERVAL_SECONDS,
    DEFAULT_SCHEDULE_CONTROL_ENABLED,
    DOMAIN,
    STALE_AUXILIARY_POLLS,
)
from .history import BayrolOperatingHistory
from .models import (
    BackwashCommandStatus,
    BayrolSnapshot,
    PumpCommandStatus,
)

_LOGGER = logging.getLogger(__name__)


class BayrolCoordinator(DataUpdateCoordinator[BayrolSnapshot]):
    """Coordinate polling and the optional guarded pump-mode command."""

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        api: BayrolApi,
    ) -> None:
        super().__init__(
            hass,
            logger=_LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=config_entry.options.get(
                    CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_SECONDS
                )
            ),
        )
        self.api = api
        self.consecutive_modbus_failures = 0
        self.consecutive_alarm_failures = 0
        self.consecutive_wui_failures = 0
        self.pump_control_enabled = config_entry.options.get(
            CONF_PUMP_CONTROL_ENABLED, DEFAULT_PUMP_CONTROL_ENABLED
        )
        self.pump_command = PumpCommandStatus()
        self.backwash_control_enabled = config_entry.options.get(
            CONF_BACKWASH_CONTROL_ENABLED,
            DEFAULT_BACKWASH_CONTROL_ENABLED,
        )
        self.backwash_command = BackwashCommandStatus()
        self.schedule_control_enabled = config_entry.options.get(
            CONF_SCHEDULE_CONTROL_ENABLED,
            DEFAULT_SCHEDULE_CONTROL_ENABLED,
        )
        self.history = BayrolOperatingHistory()
        self._timezone = ZoneInfo(hass.config.time_zone)
        self._history_store: Store[dict[str, object]] = Store(
            hass,
            1,
            f"{DOMAIN}.{config_entry.entry_id}.history",
            atomic_writes=True,
        )

    async def async_initialize_history(self) -> None:
        """Load locally persisted derived operating history."""
        self.history = BayrolOperatingHistory.from_dict(
            await self._history_store.async_load()
        )
        if self.history.observed_at is None:
            await self._async_bootstrap_history_from_recorder()

    async def _async_bootstrap_history_from_recorder(self) -> None:
        """Seed an upgrade from HA Recorder without requiring Recorder."""
        if "recorder" not in self.hass.config.components:
            return
        registry = er.async_get(self.hass)
        unique_prefix = self.config_entry.unique_id
        pump_entity_id = registry.async_get_entity_id(
            "binary_sensor", DOMAIN, f"{unique_prefix}_pump_running"
        )
        backwash_entity_id = registry.async_get_entity_id(
            "binary_sensor", DOMAIN, f"{unique_prefix}_backwash_running"
        )
        entity_ids = [
            entity_id
            for entity_id in (pump_entity_id, backwash_entity_id)
            if entity_id is not None
        ]
        if not entity_ids:
            return

        try:
            from homeassistant.components.recorder import (
                get_instance as get_recorder_instance,
            )
            from homeassistant.components.recorder import history as ha_history

            now = datetime.now(UTC)
            states = await get_recorder_instance(
                self.hass
            ).async_add_executor_job(
                partial(
                    ha_history.get_significant_states,
                    self.hass,
                    now - timedelta(days=30),
                    now,
                    entity_ids,
                    include_start_time_state=True,
                    significant_changes_only=True,
                    no_attributes=True,
                )
            )
        except Exception:  # Recorder is optional for this integration.
            _LOGGER.debug(
                "Could not bootstrap PoolManager history from Recorder",
                exc_info=True,
            )
            return

        def samples(entity_id: str | None) -> list[tuple[datetime, str]]:
            if entity_id is None:
                return []
            return [
                (state.last_changed, state.state)
                for state in states.get(entity_id, [])
                if state.state in {STATE_ON, STATE_OFF}
            ]

        self.history.bootstrap(
            now,
            samples(pump_entity_id),
            samples(backwash_entity_id),
            self._timezone,
        )

    async def async_save_history(self) -> None:
        """Persist derived operating history immediately on unload."""
        await self._history_store.async_save(self.history.as_dict())

    def _update_history(self, snapshot: BayrolSnapshot) -> None:
        """Advance history only from a fresh, confirmed WUI snapshot."""
        if snapshot.wui is None:
            return
        self.history.update(
            snapshot.updated_at,
            snapshot.wui.pump_running,
            snapshot.wui.backwash_running,
            self._timezone,
        )
        self._history_store.async_delay_save(
            self.history.as_dict, delay=300
        )

    async def async_set_pump_mode(self, mode: str) -> None:
        """Request one guarded pump mode and publish confirmed state only."""
        if not self.pump_control_enabled:
            raise BayrolWriteError("Filter-pump control is disabled")
        self.pump_command = PumpCommandStatus(
            state="pending",
            requested_mode=mode,
            updated_at=datetime.now(UTC),
        )
        self.async_update_listeners()
        try:
            confirmed_mode = await self.api.async_set_pump_mode(mode)
        except (
            BayrolAuthenticationError,
            BayrolConnectionError,
            BayrolWriteError,
            ValueError,
        ) as err:
            self.pump_command = PumpCommandStatus(
                state="failed",
                requested_mode=mode,
                updated_at=datetime.now(UTC),
                error=type(err).__name__,
            )
            self.async_update_listeners()
            raise

        self.pump_command = PumpCommandStatus(
            state="confirmed",
            requested_mode=mode,
            confirmed_mode=confirmed_mode,
            updated_at=datetime.now(UTC),
        )
        if self.data is not None and self.data.wui is not None:
            self.data = replace(
                self.data,
                wui=replace(self.data.wui, pump_mode=confirmed_mode),
            )
        self.async_update_listeners()

    async def async_set_schedule_interval(
        self,
        index: int,
        *,
        weekdays_mask: int,
        start: str,
        end: str,
        operation: str,
    ) -> dict[str, str]:
        """Program one timer interval, then publish the device's own view."""
        if not self.schedule_control_enabled:
            raise BayrolWriteError("Filter-schedule control is disabled")
        confirmed = await self.api.async_set_schedule_interval(
            index,
            weekdays_mask=weekdays_mask,
            start=start,
            end=end,
            operation=operation,
        )
        await self.async_request_refresh()
        return confirmed

    async def async_get_backwash_schedule(self) -> dict[str, str]:
        """Read the backwash timer from the device."""
        if not self.schedule_control_enabled:
            raise BayrolWriteError("Schedule control is disabled")
        return await self.api.async_get_backwash_schedule()

    async def async_set_backwash_schedule(
        self, *, cycle: str, weekdays_mask: int, start: str
    ) -> dict[str, str]:
        """Program the backwash timer through the guarded API path."""
        if not self.schedule_control_enabled:
            raise BayrolWriteError("Schedule control is disabled")
        return await self.api.async_set_backwash_schedule(
            cycle=cycle, weekdays_mask=weekdays_mask, start=start
        )

    @property
    def can_start_backwash(self) -> bool:
        """Return whether the last snapshot permits a safe manual start."""
        if not self.backwash_control_enabled or self.data is None:
            return False
        snapshot = self.data
        wui = snapshot.wui
        critical = snapshot.critical_alarm_ids
        return (
            not snapshot.modbus_error
            and not snapshot.wui_error
            and "alarm_overview" not in snapshot.xml_errors
            and snapshot.no_flow is False
            and critical == set()
            and wui is not None
            and wui.backwash_mode == "auto"
            and wui.backwash_running is False
            and wui.pump_running is True
            and wui.pump_operation == "normal"
            and self.backwash_command.state != "pending"
        )

    async def async_start_backwash(self) -> None:
        """Request the guarded one-shot backwash start."""
        if not self.can_start_backwash:
            raise BayrolWriteError(
                "Current PoolManager state does not permit backwash start"
            )
        self.backwash_command = BackwashCommandStatus(
            state="pending", updated_at=datetime.now(UTC)
        )
        self.async_update_listeners()
        try:
            await self.api.async_start_backwash()
        except (
            BayrolAuthenticationError,
            BayrolConnectionError,
            BayrolWriteError,
            ValueError,
        ) as err:
            if self.backwash_command.state == "confirmed":
                return
            self.backwash_command = BackwashCommandStatus(
                state="failed",
                updated_at=datetime.now(UTC),
                error=type(err).__name__,
            )
            self.async_update_listeners()
            raise

        self.backwash_command = BackwashCommandStatus(
            state="confirmed",
            confirmed_running=True,
            updated_at=datetime.now(UTC),
        )
        if self.data is not None and self.data.wui is not None:
            self.data = replace(
                self.data,
                wui=replace(self.data.wui, backwash_running=True),
            )
        self.async_update_listeners()

    async def _async_update_data(self) -> BayrolSnapshot:
        try:
            snapshot = await self.api.async_fetch_snapshot()
        except BayrolConnectionError as err:
            self.consecutive_modbus_failures += 1
            if (
                self.data is not None
                and self.consecutive_modbus_failures < 3
            ):
                return replace(self.data, modbus_error=True)
            raise UpdateFailed(str(err)) from err
        if snapshot.modbus_error:
            # Only Modbus is down. Bridge a short outage with the last
            # measurements, then show them as unknown; everything read over
            # HTTP stays current.
            self.consecutive_modbus_failures += 1
            if self.data is None:
                raise UpdateFailed("Modbus did not answer during setup")
            if self.consecutive_modbus_failures < STALE_AUXILIARY_POLLS:
                snapshot = replace(
                    snapshot, measurements=self.data.measurements
                )
        else:
            self.consecutive_modbus_failures = 0

        # The PM5's small HTTP server can sporadically drop one XML request.
        # Keep the last confirmed auxiliary state, but retain the fresh error
        # flags so the dedicated communication entity reports the problem.
        if self.data is None:
            self._update_history(snapshot)
            return snapshot
        # One dropped request is bridged with the last state. After several
        # in a row the old state is no longer presented as current: flow and
        # alarm entities then become unknown instead of staying "fine".
        if snapshot.active_alarms is None:
            self.consecutive_alarm_failures += 1
        else:
            self.consecutive_alarm_failures = 0
        if snapshot.wui is None and snapshot.wui_error:
            self.consecutive_wui_failures += 1
        elif snapshot.wui is not None:
            self.consecutive_wui_failures = 0
        active_alarms = (
            snapshot.active_alarms
            if snapshot.active_alarms is not None
            or self.consecutive_alarm_failures >= STALE_AUXILIARY_POLLS
            else self.data.active_alarms
        )
        canisters = {
            key: (
                value
                if value is not None
                else self.data.canisters.get(key)
            )
            for key, value in snapshot.canisters.items()
        }
        wui = (
            snapshot.wui
            if snapshot.wui is not None
            or self.consecutive_wui_failures >= STALE_AUXILIARY_POLLS
            else self.data.wui
        )
        merged = replace(
            snapshot,
            active_alarms=active_alarms,
            canisters=canisters,
            wui=wui,
        )
        if (
            self.backwash_command.state == "pending"
            and snapshot.wui is not None
            # Increased pump power alone can also come from a timer
            # interval; only the backwash status itself confirms.
            and snapshot.wui.backwash_running is True
        ):
            self.backwash_command = BackwashCommandStatus(
                state="confirmed",
                confirmed_running=True,
                updated_at=datetime.now(UTC),
            )
        self._update_history(snapshot)
        return merged
