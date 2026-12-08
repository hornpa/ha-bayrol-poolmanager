"""Config flow for BAYROL PoolManager."""

from __future__ import annotations

import asyncio
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_USERNAME,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    BayrolApi,
    BayrolAuthenticationError,
    BayrolConnectionError,
)
from .const import (
    CONF_BACKWASH_CONTROL_ENABLED,
    CONF_PUMP_ACCESS_CODE,
    CONF_PUMP_CONTROL_ENABLED,
    CONF_REDOX_ENABLED,
    CONF_SCHEDULE_CONTROL_ENABLED,
    CONF_SCAN_INTERVAL,
    CONF_UNIT_ID,
    DEFAULT_BACKWASH_CONTROL_ENABLED,
    DEFAULT_HOST,
    DEFAULT_PORT,
    DEFAULT_PUMP_CONTROL_ENABLED,
    DEFAULT_REDOX_ENABLED,
    DEFAULT_SCHEDULE_CONTROL_ENABLED,
    DEFAULT_SCAN_INTERVAL_SECONDS,
    DEFAULT_UNIT_ID,
    DOMAIN,
    MAX_SCAN_INTERVAL_SECONDS,
    MIN_SCAN_INTERVAL_SECONDS,
)
from .options import (
    PumpAccessCodeRequiredError,
    prepare_options_update,
)
from .parser import BayrolProtocolError


class BayrolConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a BAYROL PoolManager config flow."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Return the options flow for device capabilities and polling."""
        return BayrolOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Configure a local PoolManager."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input[CONF_PORT]
            unit_id = user_input[CONF_UNIT_ID]
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            api = BayrolApi(
                async_get_clientsession(self.hass),
                host,
                port,
                unit_id,
                username,
                password,
            )
            try:
                await api.async_probe()
                await api.async_probe_wui()
            except BayrolAuthenticationError:
                errors["base"] = "invalid_auth"
            except (BayrolConnectionError, OSError, asyncio.TimeoutError):
                errors["base"] = "cannot_connect"
            except BayrolProtocolError:
                errors["base"] = "invalid_response"
            else:
                await self.async_set_unique_id(
                    f"{host.lower()}:{port}:{unit_id}"
                )
                self._abort_if_unique_id_configured(
                    updates={CONF_HOST: host}
                )
                return self.async_create_entry(
                    title=f"BAYROL PoolManager ({host})",
                    data={
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_UNIT_ID: unit_id,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_HOST,
                    default=(
                        user_input.get(CONF_HOST, DEFAULT_HOST)
                        if user_input
                        else DEFAULT_HOST
                    ),
                ): cv.string,
                vol.Required(
                    CONF_PORT,
                    default=(
                        user_input.get(CONF_PORT, DEFAULT_PORT)
                        if user_input
                        else DEFAULT_PORT
                    ),
                ): cv.port,
                vol.Required(
                    CONF_UNIT_ID,
                    default=(
                        user_input.get(CONF_UNIT_ID, DEFAULT_UNIT_ID)
                        if user_input
                        else DEFAULT_UNIT_ID
                    ),
                ): vol.All(vol.Coerce(int), vol.Range(min=0, max=247)),
                vol.Required(
                    CONF_USERNAME,
                    default=(
                        user_input.get(CONF_USERNAME, "")
                        if user_input
                        else ""
                    ),
                ): cv.string,
                vol.Required(CONF_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(
                        type=selector.TextSelectorType.PASSWORD
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors
        )


class BayrolOptionsFlow(config_entries.OptionsFlowWithReload):
    """Configure PoolManager capabilities and guarded pump control."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage device capabilities, polling, and pump control opt-in."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                new_data, new_options = prepare_options_update(
                    self.config_entry.data, user_input
                )
            except PumpAccessCodeRequiredError:
                errors[CONF_PUMP_ACCESS_CODE] = "access_code_required"
            else:
                if new_data != self.config_entry.data:
                    self.hass.config_entries.async_update_entry(
                        self.config_entry, data=new_data
                    )
                    if new_options == dict(self.config_entry.options):
                        # Unchanged options trigger no reload, but the API
                        # object still holds the previous access code.
                        self.hass.config_entries.async_schedule_reload(
                            self.config_entry.entry_id
                        )
                return self.async_create_entry(
                    title="", data=new_options
                )

        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_REDOX_ENABLED,
                    default=(
                        user_input.get(
                            CONF_REDOX_ENABLED, DEFAULT_REDOX_ENABLED
                        )
                        if user_input
                        else options.get(
                            CONF_REDOX_ENABLED, DEFAULT_REDOX_ENABLED
                        )
                    ),
                ): cv.boolean,
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=(
                        user_input.get(
                            CONF_SCAN_INTERVAL,
                            DEFAULT_SCAN_INTERVAL_SECONDS,
                        )
                        if user_input
                        else options.get(
                            CONF_SCAN_INTERVAL,
                            DEFAULT_SCAN_INTERVAL_SECONDS,
                        )
                    ),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(
                        min=MIN_SCAN_INTERVAL_SECONDS,
                        max=MAX_SCAN_INTERVAL_SECONDS,
                    ),
                ),
                vol.Required(
                    CONF_BACKWASH_CONTROL_ENABLED,
                    default=(
                        user_input.get(
                            CONF_BACKWASH_CONTROL_ENABLED,
                            DEFAULT_BACKWASH_CONTROL_ENABLED,
                        )
                        if user_input
                        else options.get(
                            CONF_BACKWASH_CONTROL_ENABLED,
                            DEFAULT_BACKWASH_CONTROL_ENABLED,
                        )
                    ),
                ): cv.boolean,
                vol.Required(
                    CONF_PUMP_CONTROL_ENABLED,
                    default=(
                        user_input.get(
                            CONF_PUMP_CONTROL_ENABLED,
                            DEFAULT_PUMP_CONTROL_ENABLED,
                        )
                        if user_input
                        else options.get(
                            CONF_PUMP_CONTROL_ENABLED,
                            DEFAULT_PUMP_CONTROL_ENABLED,
                        )
                    ),
                ): cv.boolean,
                vol.Required(
                    CONF_SCHEDULE_CONTROL_ENABLED,
                    default=(
                        user_input.get(
                            CONF_SCHEDULE_CONTROL_ENABLED,
                            DEFAULT_SCHEDULE_CONTROL_ENABLED,
                        )
                        if user_input
                        else options.get(
                            CONF_SCHEDULE_CONTROL_ENABLED,
                            DEFAULT_SCHEDULE_CONTROL_ENABLED,
                        )
                    ),
                ): cv.boolean,
                vol.Optional(CONF_PUMP_ACCESS_CODE): selector.TextSelector(
                    selector.TextSelectorConfig(
                        type=selector.TextSelectorType.PASSWORD
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="init", data_schema=schema, errors=errors
        )
