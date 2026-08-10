"""Guarded one-shot backwash start for BAYROL PoolManager."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
from .const import DOMAIN
from .coordinator import BayrolCoordinator
from .entity import BayrolEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the explicitly enabled backwash-start button."""
    coordinator: BayrolCoordinator = entry.runtime_data
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{entry.unique_id}_backwash_start"
    )
    if entity_id is not None:
        registry_entry = registry.async_get(entity_id)
        if (
            not coordinator.backwash_control_enabled
            and registry_entry.disabled_by is None
        ):
            registry.async_update_entity(
                entity_id,
                disabled_by=RegistryEntryDisabler.INTEGRATION,
            )
            hass.states.async_remove(entity_id)
        elif (
            coordinator.backwash_control_enabled
            and registry_entry.disabled_by
            is RegistryEntryDisabler.INTEGRATION
        ):
            registry.async_update_entity(entity_id, disabled_by=None)
    if coordinator.backwash_control_enabled:
        async_add_entities([BayrolBackwashStartButton(coordinator)])


class BayrolBackwashStartButton(BayrolEntity, ButtonEntity):
    """Start the device-managed backwash program exactly once."""

    _attr_translation_key = "backwash_start"
    _attr_icon = "mdi:water-sync"

    def __init__(self, coordinator: BayrolCoordinator) -> None:
        """Initialize the guarded backwash button."""
        super().__init__(coordinator, "backwash_start")

    @property
    def available(self) -> bool:
        """Expose the button only when all start preconditions are true."""
        return super().available and self.coordinator.can_start_backwash

    async def async_press(self) -> None:
        """Request one guarded start and require device confirmation."""
        try:
            await self.coordinator.async_start_backwash()
        except (
            BayrolAuthenticationError,
            BayrolConnectionError,
            BayrolWriteError,
            ValueError,
        ) as err:
            raise HomeAssistantError(
                "The PoolManager did not confirm the backwash start"
            ) from err
