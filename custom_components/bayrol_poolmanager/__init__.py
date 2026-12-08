"""BAYROL PoolManager integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USERNAME,
)
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
import voluptuous as vol

from .api import (
    BayrolApi,
    BayrolAuthenticationError,
    BayrolConnectionError,
    BayrolWriteError,
)
from .parser import BayrolProtocolError
from .const import (
    CONF_BACKWASH_CONTROL_ENABLED,
    CONF_PUMP_ACCESS_CODE,
    CONF_PUMP_CONTROL_ENABLED,
    CONF_REDOX_ENABLED,
    CONF_SCHEDULE_CONTROL_ENABLED,
    CONF_UNIT_ID,
    DEFAULT_BACKWASH_CONTROL_ENABLED,
    DEFAULT_PUMP_CONTROL_ENABLED,
    DEFAULT_REDOX_ENABLED,
    DEFAULT_SCHEDULE_CONTROL_ENABLED,
    DOMAIN,
    PLATFORMS,
    SCHEDULE_WEEKDAYS,
    SERVICE_SET_FILTER_SCHEDULE,
    WUI_SCHEDULE_OPERATION_VALUES,
)
from .coordinator import BayrolCoordinator

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_INTERVAL = "interval"
ATTR_WEEKDAYS = "weekdays"
ATTR_START = "start"
ATTR_END = "end"
ATTR_OPERATION = "operation"

SET_FILTER_SCHEDULE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_INTERVAL): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=6)
        ),
        vol.Required(ATTR_WEEKDAYS): vol.All(
            cv.ensure_list, [vol.In(SCHEDULE_WEEKDAYS)], vol.Unique()
        ),
        vol.Required(ATTR_START): cv.time,
        vol.Required(ATTR_END): cv.time,
        vol.Required(ATTR_OPERATION): vol.In(
            tuple(WUI_SCHEDULE_OPERATION_VALUES)
        ),
    }
)


def _coordinator_for_call(
    hass: HomeAssistant, call: ServiceCall
) -> BayrolCoordinator:
    """Resolve the one PoolManager a service call addresses."""
    entries = [
        entry
        for entry in hass.config_entries.async_loaded_entries(DOMAIN)
        if isinstance(getattr(entry, "runtime_data", None), BayrolCoordinator)
    ]
    entry_id = call.data.get(ATTR_CONFIG_ENTRY_ID)
    if entry_id is not None:
        entries = [entry for entry in entries if entry.entry_id == entry_id]
    if len(entries) != 1:
        raise ServiceValidationError(
            "Exactly one loaded PoolManager must match; pass config_entry_id"
        )
    return entries[0].runtime_data


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the integration-wide filter-schedule action."""

    async def async_set_filter_schedule(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator_for_call(hass, call)
        if not coordinator.schedule_control_enabled:
            raise ServiceValidationError(
                "Filter-schedule control is disabled in the integration options"
            )
        weekdays_mask = sum(
            1 << SCHEDULE_WEEKDAYS.index(day)
            for day in call.data[ATTR_WEEKDAYS]
        )
        try:
            confirmed = await coordinator.async_set_schedule_interval(
                call.data[ATTR_INTERVAL],
                weekdays_mask=weekdays_mask,
                start=call.data[ATTR_START].strftime("%H:%M:%S"),
                end=call.data[ATTR_END].strftime("%H:%M:%S"),
                operation=call.data[ATTR_OPERATION],
            )
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        except (
            BayrolAuthenticationError,
            BayrolConnectionError,
            BayrolProtocolError,
            BayrolWriteError,
        ) as err:
            raise HomeAssistantError(
                "The PoolManager did not confirm the requested schedule"
            ) from err
        return {"interval": call.data[ATTR_INTERVAL], **confirmed}

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_FILTER_SCHEDULE,
        async_set_filter_schedule,
        schema=SET_FILTER_SCHEDULE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True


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
        schedule_control_enabled=entry.options.get(
            CONF_SCHEDULE_CONTROL_ENABLED,
            DEFAULT_SCHEDULE_CONTROL_ENABLED,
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
