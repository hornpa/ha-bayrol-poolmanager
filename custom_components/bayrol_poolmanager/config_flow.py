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

        return self.async_show_form(
            step_id="user",
            data_schema=self._connection_schema(user_input),
            errors=errors,
        )

    def _connection_schema(
        self,
        user_input: dict[str, Any] | None,
        current: dict[str, Any] | None = None,
    ) -> vol.Schema:
        """Build the connection form, prefilled from input or an entry."""
        current = current or {}

        def default(key: str, fallback: Any) -> Any:
            if user_input and key in user_input:
                return user_input[key]
            return current.get(key, fallback)

        return vol.Schema(
            {
                vol.Required(
                    CONF_HOST, default=default(CONF_HOST, DEFAULT_HOST)
                ): cv.string,
                vol.Required(
                    CONF_PORT, default=default(CONF_PORT, DEFAULT_PORT)
                ): cv.port,
                vol.Required(
                    CONF_UNIT_ID,
                    default=default(CONF_UNIT_ID, DEFAULT_UNIT_ID),
                ): vol.All(vol.Coerce(int), vol.Range(min=0, max=247)),
                vol.Required(
                    CONF_USERNAME, default=default(CONF_USERNAME, "")
                ): cv.string,
                vol.Required(CONF_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(
                        type=selector.TextSelectorType.PASSWORD
                    )
                ),
            }
        )

    async def _async_probe(
        self, user_input: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, str]]:
        """Normalize the connection input and test it against the device."""
        data = {
            CONF_HOST: user_input[CONF_HOST].strip(),
            CONF_PORT: user_input[CONF_PORT],
            CONF_UNIT_ID: user_input[CONF_UNIT_ID],
            CONF_USERNAME: user_input[CONF_USERNAME].strip(),
            CONF_PASSWORD: user_input[CONF_PASSWORD],
        }
        errors: dict[str, str] = {}
        api = BayrolApi(
            async_get_clientsession(self.hass),
            data[CONF_HOST],
            data[CONF_PORT],
            data[CONF_UNIT_ID],
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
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
        return data, errors

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Change address or credentials of an existing PoolManager.

        The unique ID is kept on purpose, so all entities and their history
        stay attached when the device moves to another address.
        """
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await self._async_probe(user_input)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry,
                    title=f"BAYROL PoolManager ({data[CONF_HOST]})",
                    data_updates=data,
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self._connection_schema(user_input, dict(entry.data)),
            errors=errors,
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
