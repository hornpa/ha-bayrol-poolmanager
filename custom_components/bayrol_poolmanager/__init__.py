"""BAYROL PoolManager integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USERNAME,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import BayrolApi
from .const import (
    CONF_BACKWASH_CONTROL_ENABLED,
    CONF_PUMP_ACCESS_CODE,
    CONF_PUMP_CONTROL_ENABLED,
    CONF_REDOX_ENABLED,
    CONF_UNIT_ID,
    DEFAULT_BACKWASH_CONTROL_ENABLED,
    DEFAULT_PUMP_CONTROL_ENABLED,
    DEFAULT_REDOX_ENABLED,
    PLATFORMS,
)
from .coordinator import BayrolCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry
) -> bool:
    """Set up a BAYROL PoolManager config entry."""
    api = BayrolApi(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_PORT],
        entry.data[CONF_UNIT_ID],
        entry.data.get(CONF_USERNAME),
        entry.data.get(CONF_PASSWORD),
        redox_enabled=entry.options.get(
            CONF_REDOX_ENABLED, DEFAULT_REDOX_ENABLED
        ),
        pump_control_enabled=entry.options.get(
            CONF_PUMP_CONTROL_ENABLED, DEFAULT_PUMP_CONTROL_ENABLED
        ),
        pump_access_code=entry.data.get(CONF_PUMP_ACCESS_CODE),
        backwash_control_enabled=entry.options.get(
            CONF_BACKWASH_CONTROL_ENABLED,
            DEFAULT_BACKWASH_CONTROL_ENABLED,
        ),
    )
    coordinator = BayrolCoordinator(hass, entry, api)
    await coordinator.async_initialize_history()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: ConfigEntry
) -> bool:
    """Unload a BAYROL PoolManager config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(
        entry, PLATFORMS
    )
    if unloaded:
        coordinator: BayrolCoordinator = entry.runtime_data
        await coordinator.async_save_history()
    return unloaded
    DEFAULT_BACKWASH_CONTROL_ENABLED,
