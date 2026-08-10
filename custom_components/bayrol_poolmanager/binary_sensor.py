"""Binary sensor entities for BAYROL PoolManager."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import BayrolCoordinator
from .entity import BayrolEntity


@dataclass(frozen=True, kw_only=True)
class BayrolBinarySensorDescription(BinarySensorEntityDescription):
    """Describe a PoolManager binary sensor."""

    source: str


BINARY_SENSORS: tuple[BayrolBinarySensorDescription, ...] = (
    BayrolBinarySensorDescription(
        key="flow",
        translation_key="flow",
        device_class=BinarySensorDeviceClass.RUNNING,
        source="flow",
    ),
    BayrolBinarySensorDescription(
        key="alarm",
        translation_key="alarm",
        device_class=BinarySensorDeviceClass.PROBLEM,
        source="alarm",
    ),
    BayrolBinarySensorDescription(
        key="critical_alarm",
        translation_key="critical_alarm",
        device_class=BinarySensorDeviceClass.PROBLEM,
        source="critical",
    ),
    BayrolBinarySensorDescription(
        key="warning",
        translation_key="warning",
        device_class=BinarySensorDeviceClass.PROBLEM,
        source="warning",
    ),
    BayrolBinarySensorDescription(
        key="read_problem",
        translation_key="read_problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        source="read_problem",
    ),
    BayrolBinarySensorDescription(
        key="pump_running",
        translation_key="pump_running",
        device_class=BinarySensorDeviceClass.RUNNING,
        source="pump_running",
    ),
    BayrolBinarySensorDescription(
        key="backwash_running",
        translation_key="backwash_running",
        device_class=BinarySensorDeviceClass.RUNNING,
        source="backwash_running",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up PoolManager binary sensors."""
    coordinator: BayrolCoordinator = entry.runtime_data
    async_add_entities(
        BayrolBinarySensor(coordinator, description)
        for description in BINARY_SENSORS
    )


class BayrolBinarySensor(BayrolEntity, BinarySensorEntity):
    """Representation of a PoolManager binary sensor."""

    entity_description: BayrolBinarySensorDescription

    def __init__(
        self,
        coordinator: BayrolCoordinator,
        description: BayrolBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Alarm XML is required for these entities."""
        source = self.entity_description.source
        if source == "read_problem":
            return super().available
        if source == "pump_running":
            return (
                super().available
                and self.coordinator.data.wui is not None
                and self.coordinator.data.wui.pump_running is not None
            )
        if source == "backwash_running":
            return (
                super().available
                and self.coordinator.data.wui is not None
                and self.coordinator.data.wui.backwash_running is not None
            )
        return (
            super().available
            and self.coordinator.data.active_alarms is not None
        )

    @property
    def is_on(self) -> bool | None:
        """Return the binary state."""
        snapshot = self.coordinator.data
        source = self.entity_description.source
        if source == "read_problem":
            return bool(
                snapshot.modbus_error
                or snapshot.xml_errors
                or snapshot.wui_error
            )
        if source == "pump_running":
            return snapshot.wui.pump_running if snapshot.wui else None
        if source == "backwash_running":
            return (
                snapshot.wui.backwash_running if snapshot.wui else None
            )
        if source == "flow":
            return None if snapshot.no_flow is None else not snapshot.no_flow
        if source == "alarm":
            alarms = snapshot.actionable_alarm_ids
        elif source == "critical":
            alarms = snapshot.critical_alarm_ids
        else:
            alarms = snapshot.warning_alarm_ids
        return None if alarms is None else bool(alarms)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose active IDs and labels on aggregate alarm entities."""
        source = self.entity_description.source
        if source == "read_problem":
            return {
                "modbus_error": self.coordinator.data.modbus_error,
                "consecutive_modbus_failures": (
                    self.coordinator.consecutive_modbus_failures
                ),
                "xml_errors": list(self.coordinator.data.xml_errors),
                "wui_error": self.coordinator.data.wui_error,
            }
        if source in {"pump_running", "backwash_running"}:
            return None
        if source == "flow":
            return None
        alarms = self.coordinator.data.active_alarms
        if alarms is None:
            return None
        return {
            "active_alarm_ids": sorted(alarms),
            "active_alarm_labels": [
                alarms[alarm_id] for alarm_id in sorted(alarms)
            ],
        }
