"""Base entity for BAYROL PoolManager."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import BayrolCoordinator


class BayrolEntity(CoordinatorEntity[BayrolCoordinator]):
    """Common PoolManager entity properties."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: BayrolCoordinator, entity_key: str
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = (
            f"{coordinator.config_entry.unique_id}_{entity_key}"
        )

    @property
    def device_info(self) -> DeviceInfo:
        """Return the PoolManager device information."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.config_entry.unique_id)},
            name="BAYROL PoolManager",
            manufacturer="BAYROL",
            model="PoolManager PM5",
            configuration_url=self.coordinator.api.configuration_url,
        )
