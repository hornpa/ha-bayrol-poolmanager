"""Guarded filter-pump mode control for BAYROL PoolManager."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.entity_registry import RegistryEntryDisabler

from .api import (
    BayrolAuthenticationError,
    BayrolConnectionError,
    BayrolWriteError,
)
from .const import DOMAIN, WUI_PUMP_MODE_VALUES
from .coordinator import BayrolCoordinator
from .entity import BayrolEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the opt-in filter-pump mode select."""
    coordinator: BayrolCoordinator = entry.runtime_data
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "select", DOMAIN, f"{entry.unique_id}_pump_mode_control"
    )
    if entity_id is not None:
        registry_entry = registry.async_get(entity_id)
        if (
            not coordinator.pump_control_enabled
            and registry_entry.disabled_by is None
        ):
            registry.async_update_entity(
                entity_id,
                disabled_by=RegistryEntryDisabler.INTEGRATION,
            )
            hass.states.async_remove(entity_id)
        elif (
            coordinator.pump_control_enabled
            and registry_entry.disabled_by
            is RegistryEntryDisabler.INTEGRATION
        ):
            registry.async_update_entity(entity_id, disabled_by=None)
    if coordinator.pump_control_enabled:
        async_add_entities([BayrolPumpModeSelect(coordinator)])


class BayrolPumpModeSelect(BayrolEntity, SelectEntity):
    """Non-optimistic control for the allowlisted filter-pump mode."""

    _attr_translation_key = "pump_mode_control"
    _attr_icon = "mdi:pump"
    _attr_options = list(WUI_PUMP_MODE_VALUES)

    def __init__(self, coordinator: BayrolCoordinator) -> None:
        """Initialize the filter-pump select."""
        super().__init__(coordinator, "pump_mode_control")

    @property
    def available(self) -> bool:
        """Require a fresh WUI mode before allowing user interaction."""
        return (
            super().available
            and self.coordinator.pump_control_enabled
            and self.coordinator.data.wui is not None
        )

    @property
    def current_option(self) -> str | None:
        """Return only the mode confirmed by the PoolManager."""
        wui = self.coordinator.data.wui
        return wui.pump_mode if wui else None

    async def async_select_option(self, option: str) -> None:
        """Request a pump mode through the guarded coordinator path."""
        try:
            await self.coordinator.async_set_pump_mode(option)
        except (
            BayrolAuthenticationError,
            BayrolConnectionError,
            BayrolWriteError,
            ValueError,
        ) as err:
            raise HomeAssistantError(
                "The PoolManager did not confirm the requested pump mode"
            ) from err
