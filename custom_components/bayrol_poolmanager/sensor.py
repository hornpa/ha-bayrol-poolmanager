"""Sensor entities for BAYROL PoolManager."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    UnitOfElectricPotential,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.entity_registry import RegistryEntryDisabler

from .const import CONF_REDOX_ENABLED, DEFAULT_REDOX_ENABLED, DOMAIN
from .coordinator import BayrolCoordinator
from .entity import BayrolEntity


@dataclass(frozen=True, kw_only=True)
class BayrolSensorDescription(SensorEntityDescription):
    """Describe a PoolManager sensor."""

    source: str = "measurement"
    flow_dependent: bool = False
    requires_redox: bool = False
    requires_control: bool = False
    requires_backwash_control: bool = False


SENSORS: tuple[BayrolSensorDescription, ...] = (
    BayrolSensorDescription(
        key="ph",
        translation_key="ph",
        # Home Assistant's pH device class is unitless; a "pH" unit would
        # break long-term statistics.
        device_class=SensorDeviceClass.PH,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        flow_dependent=True,
    ),
    BayrolSensorDescription(
        key="chlorine",
        translation_key="chlorine",
        native_unit_of_measurement="mg/L",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        flow_dependent=True,
    ),
    BayrolSensorDescription(
        key="redox",
        translation_key="redox",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.MILLIVOLT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        flow_dependent=True,
        requires_redox=True,
    ),
    BayrolSensorDescription(
        key="water_temperature",
        translation_key="water_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    BayrolSensorDescription(
        key="battery_voltage",
        translation_key="battery_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    BayrolSensorDescription(
        key="ph_setpoint",
        translation_key="ph_setpoint",
        device_class=SensorDeviceClass.PH,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    BayrolSensorDescription(
        key="chlorine_setpoint",
        translation_key="chlorine_setpoint",
        native_unit_of_measurement="mg/L",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    BayrolSensorDescription(
        key="redox_setpoint",
        translation_key="redox_setpoint",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.MILLIVOLT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        requires_redox=True,
    ),
    BayrolSensorDescription(
        key="ph_minus_canister_l",
        translation_key="ph_minus_canister",
        native_unit_of_measurement=UnitOfVolume.LITERS,
        state_class=SensorStateClass.MEASUREMENT,
        source="canister",
        suggested_display_precision=1,
    ),
    BayrolSensorDescription(
        key="chlorine_canister_l",
        translation_key="chlorine_canister",
        native_unit_of_measurement=UnitOfVolume.LITERS,
        state_class=SensorStateClass.MEASUREMENT,
        source="canister",
        suggested_display_precision=1,
    ),
    BayrolSensorDescription(
        key="alarm_status",
        translation_key="alarm_status",
        device_class=SensorDeviceClass.ENUM,
        options=["ok", "warning", "critical"],
        source="alarm_status",
    ),
    BayrolSensorDescription(
        key="pump_mode",
        translation_key="pump_mode",
        device_class=SensorDeviceClass.ENUM,
        options=["eco", "normal", "high", "auto", "off"],
        source="pump_mode",
    ),
    BayrolSensorDescription(
        key="backwash_mode",
        translation_key="backwash_mode",
        device_class=SensorDeviceClass.ENUM,
        options=["auto", "off"],
        source="backwash_mode",
    ),
    BayrolSensorDescription(
        key="pump_active_operation",
        translation_key="pump_active_operation",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "off",
            "normal",
            "elevated",
            "eco",
            "high",
            "active",
            "unknown",
        ],
        source="pump_active_operation",
    ),
    BayrolSensorDescription(
        key="active_schedules",
        translation_key="active_schedules",
        source="active_schedules",
    ),
    BayrolSensorDescription(
        key="pump_runtime_today",
        translation_key="pump_runtime_today",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        # Resets at local midnight; TOTAL_INCREASING treats the drop as a
        # new cycle instead of a negative step.
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
        source="pump_runtime_today",
    ),
    BayrolSensorDescription(
        key="last_backwash",
        translation_key="last_backwash",
        device_class=SensorDeviceClass.TIMESTAMP,
        source="last_backwash",
    ),
    BayrolSensorDescription(
        key="last_backwash_duration",
        translation_key="last_backwash_duration",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        source="last_backwash_duration",
    ),
    BayrolSensorDescription(
        key="pump_control_status",
        translation_key="pump_control_status",
        device_class=SensorDeviceClass.ENUM,
        options=["idle", "pending", "confirmed", "failed"],
        source="pump_control_status",
        requires_control=True,
    ),
    BayrolSensorDescription(
        key="backwash_control_status",
        translation_key="backwash_control_status",
        device_class=SensorDeviceClass.ENUM,
        options=["idle", "pending", "confirmed", "failed"],
        source="backwash_control_status",
        requires_backwash_control=True,
    ),
    BayrolSensorDescription(
        key="last_update",
        translation_key="last_update",
        device_class=SensorDeviceClass.TIMESTAMP,
        source="last_update",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up PoolManager sensors."""
    coordinator: BayrolCoordinator = entry.runtime_data
    redox_enabled = entry.options.get(
        CONF_REDOX_ENABLED, DEFAULT_REDOX_ENABLED
    )
    control_enabled = coordinator.pump_control_enabled
    backwash_control_enabled = coordinator.backwash_control_enabled
    registry = er.async_get(hass)
    capability_entities = (
        ("redox", redox_enabled),
        ("redox_setpoint", redox_enabled),
        ("pump_control_status", control_enabled),
        ("backwash_control_status", backwash_control_enabled),
    )
    for key, enabled in capability_entities:
        entity_id = registry.async_get_entity_id(
            "sensor", DOMAIN, f"{entry.unique_id}_{key}"
        )
        if entity_id is None:
            continue
        registry_entry = registry.async_get(entity_id)
        if not enabled and registry_entry.disabled_by is None:
            registry.async_update_entity(
                entity_id,
                disabled_by=RegistryEntryDisabler.INTEGRATION,
            )
            hass.states.async_remove(entity_id)
        elif (
            enabled
            and registry_entry.disabled_by
            is RegistryEntryDisabler.INTEGRATION
        ):
            registry.async_update_entity(entity_id, disabled_by=None)
    async_add_entities(
        BayrolSensor(coordinator, description)
        for description in SENSORS
        if redox_enabled or not description.requires_redox
        if control_enabled or not description.requires_control
        if (
            backwash_control_enabled
            or not description.requires_backwash_control
        )
    )


class BayrolSensor(BayrolEntity, SensorEntity):
    """Representation of a PoolManager sensor."""

    entity_description: BayrolSensorDescription

    def __init__(
        self,
        coordinator: BayrolCoordinator,
        description: BayrolSensorDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Return whether this individual value is valid."""
        if not super().available:
            return False
        snapshot = self.coordinator.data
        description = self.entity_description
        # Probe readings are only meaningful with confirmed flow; an
        # unknown flow state (alarm overview unavailable) does not qualify.
        if description.flow_dependent and snapshot.no_flow is not False:
            return False
        if description.source == "canister":
            return snapshot.canisters.get(description.key) is not None
        if description.source == "alarm_status":
            return snapshot.alarm_severity is not None
        if description.source == "pump_runtime_today":
            return self.coordinator.history.runtime_date is not None
        if description.source == "last_backwash":
            return self.coordinator.history.last_backwash_at is not None
        if description.source == "last_backwash_duration":
            return (
                self.coordinator.history.last_backwash_duration_seconds
                is not None
            )
        if description.source == "pump_control_status":
            return self.coordinator.pump_control_enabled
        if description.source == "backwash_control_status":
            return self.coordinator.backwash_control_enabled
        if description.source in {
            "pump_mode",
            "backwash_mode",
            "pump_active_operation",
            "active_schedules",
        }:
            return snapshot.wui is not None
        return True

    @property
    def native_value(self) -> float | str | datetime | None:
        """Return the current sensor value."""
        snapshot = self.coordinator.data
        description = self.entity_description
        if description.source == "measurement":
            return snapshot.measurements.get(description.key)
        if description.source == "canister":
            return snapshot.canisters.get(description.key)
        if description.source == "alarm_status":
            return snapshot.alarm_severity
        if description.source == "pump_mode":
            return snapshot.wui.pump_mode if snapshot.wui else None
        if description.source == "backwash_mode":
            return snapshot.wui.backwash_mode if snapshot.wui else None
        if description.source == "pump_active_operation":
            return snapshot.wui.pump_operation if snapshot.wui else None
        if description.source == "active_schedules":
            return (
                snapshot.wui.active_schedule_count
                if snapshot.wui
                else None
            )
        if description.source == "last_update":
            return snapshot.updated_at
        if description.source == "pump_runtime_today":
            return self.coordinator.history.pump_runtime_seconds / 3600
        if description.source == "last_backwash":
            return self.coordinator.history.last_backwash_at
        if description.source == "last_backwash_duration":
            duration = (
                self.coordinator.history.last_backwash_duration_seconds
            )
            return duration / 60 if duration is not None else None
        if description.source == "pump_control_status":
            return self.coordinator.pump_command.state
        if description.source == "backwash_control_status":
            return self.coordinator.backwash_command.state
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose alarm details only on the aggregate status entity."""
        source = self.entity_description.source
        if source == "active_schedules":
            wui = self.coordinator.data.wui
            return (
                {
                    "intervals": [
                        schedule.as_dict() for schedule in wui.schedules
                    ]
                }
                if wui
                else None
            )
        if source == "pump_active_operation":
            wui = self.coordinator.data.wui
            return {"raw_text": wui.pump_active_text} if wui else None
        if source == "pump_runtime_today":
            return {"date": self.coordinator.history.runtime_date}
        if source == "pump_control_status":
            return self.coordinator.pump_command.as_dict()
        if source == "backwash_control_status":
            return self.coordinator.backwash_command.as_dict()
        if source == "alarm_status":
            alarms = self.coordinator.data.active_alarms
            if alarms is None:
                return {"xml_errors": self.coordinator.data.xml_errors}
            return {
                "active_alarm_ids": sorted(alarms),
                "active_alarm_labels": [
                    alarms[alarm_id] for alarm_id in sorted(alarms)
                ],
                "xml_errors": self.coordinator.data.xml_errors,
            }
        return None
