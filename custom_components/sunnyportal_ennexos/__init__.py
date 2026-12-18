"""Sunny Portal ennexOS: read plant, battery, EV charger and all measurement channels from the SMA portal."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant

from .api import SunnyPortalClient
from .coordinator import SunnyPortalCoordinator

PLATFORMS = [Platform.SENSOR]

type SunnyPortalConfigEntry = ConfigEntry[SunnyPortalCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: SunnyPortalConfigEntry) -> bool:
    client = SunnyPortalClient(entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
    coordinator = SunnyPortalCoordinator(hass, entry, client)
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await client.close()
        raise
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SunnyPortalConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.client.close()
    return unloaded
