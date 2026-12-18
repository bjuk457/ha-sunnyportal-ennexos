"""Diagnostics without credentials, serial numbers or addresses."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

TO_REDACT = {
    CONF_USERNAME,
    CONF_PASSWORD,
    "serial",
    "internalSerialNumber",
    "customerSerialNumber",
    "pic",
    "ipAddress",
    "description",
}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry) -> dict[str, Any]:
    coordinator = entry.runtime_data
    data = asdict(coordinator.data) if coordinator.data else {}
    for key in ("live", "energy"):
        data[key] = {f"{c} {ch}": v for (c, ch), v in data.get(key, {}).items()}
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "timezone": coordinator.timezone,
        "devices": async_redact_data(coordinator.devices, TO_REDACT),
        "channels": coordinator.channels,
        "data": data,
    }
