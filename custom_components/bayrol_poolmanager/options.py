"""Pure option-normalization helpers for BAYROL PoolManager."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .const import CONF_PUMP_ACCESS_CODE, CONF_PUMP_CONTROL_ENABLED


class PumpAccessCodeRequiredError(ValueError):
    """Raised when pump control is enabled without an access code."""


def prepare_options_update(
    entry_data: Mapping[str, Any], user_input: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return updated entry data and secret-free integration options."""
    new_options = dict(user_input)
    access_code = str(
        new_options.pop(CONF_PUMP_ACCESS_CODE, "")
    ).strip()
    control_enabled = bool(new_options[CONF_PUMP_CONTROL_ENABLED])
    existing_code = entry_data.get(CONF_PUMP_ACCESS_CODE)

    if control_enabled and not (access_code or existing_code):
        raise PumpAccessCodeRequiredError

    new_data = dict(entry_data)
    if control_enabled and access_code:
        new_data[CONF_PUMP_ACCESS_CODE] = access_code
    elif not control_enabled:
        new_data.pop(CONF_PUMP_ACCESS_CODE, None)

    return new_data, new_options
