"""Coordinator: one poll every 5 minutes for widgets, live channels and daily energy."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import SunnyPortalAuthError, SunnyPortalClient, SunnyPortalError
from .const import CONF_PLANT_ID, DOMAIN, SCAN_INTERVAL, SERIES_LOOKBACK
from .parse import add_consumption, ENERGY_CHANNELS, channel_pairs, day_bounds, ev_chargers, iso_utc, latest_values

_LOGGER = logging.getLogger(__name__)


@dataclass
class PortalData:
    energybalance: dict[str, Any] | None = None
    battery: dict[str, Any] | None = None
    emobility: dict[str, dict[str, Any]] = field(default_factory=dict)
    live: dict[tuple[str, str], float] = field(default_factory=dict)
    energy: dict[tuple[str, str], float] = field(default_factory=dict)


class SunnyPortalCoordinator(DataUpdateCoordinator[PortalData]):
    """Reads everything the portal offers for one plant."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: SunnyPortalClient) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.client = client
        self.plant_id: str = entry.data[CONF_PLANT_ID]
        self.plant: dict[str, Any] = {}
        self.devices: dict[str, dict[str, Any]] = {}
        self.channels: list[tuple[str, str, str]] = []
        self.timezone = "UTC"

    async def _async_setup(self) -> None:
        """Read plant, devices and the channel list once per setup (reload the entry to pick up new devices)."""
        try:
            self.plant = await self.client.get_plant(self.plant_id) or {}
            devices = await self.client.get_devices(self.plant_id)
            channels = await self.client.get_channels(self.plant_id)
        except SunnyPortalAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SunnyPortalError as err:
            raise UpdateFailed(str(err)) from err
        self.timezone = self.plant.get("timezone") or "UTC"
        self.devices = {str(d["deviceId"]): d for d in devices if not d.get("deactivatedAt")}
        self.channels = channel_pairs(channels)

    @property
    def components(self) -> list[str]:
        return [self.plant_id, *self.devices]

    async def _async_update_data(self) -> PortalData:
        data = PortalData()
        errors: list[str] = []

        async def guarded(coro):
            try:
                return await coro
            except SunnyPortalAuthError:
                raise
            except SunnyPortalError as err:
                errors.append(str(err))
                _LOGGER.debug("Sunny Portal request failed: %s", err)
                return None

        now = dt_util.utcnow()
        try:
            data.energybalance = await guarded(self.client.get_widget("energybalance", self.plant_id))
            data.battery = await guarded(self.client.get_widget("battery", self.plant_id))
            for device in ev_chargers(list(self.devices.values())):
                widget = await guarded(self.client.get_widget("emobility", str(device["deviceId"])))
                if widget:
                    data.emobility[str(device["deviceId"])] = widget

            live_items = [
                {"componentId": c, "channelId": ch, "resolution": "FiveMinutes", "timezone": self.timezone, "aggregate": "Avg"}
                for c, ch, _ in self.channels
            ]
            if live_items:
                series = await guarded(self.client.search(live_items, iso_utc(now - SERIES_LOOKBACK), iso_utc(now)))
                data.live = latest_values(series or [], {(c, ch) for c, ch, _ in self.channels})

            energy_items = [
                {
                    "componentId": c,
                    "channelId": ch,
                    "resolution": "OneDay",
                    "timezone": self.timezone,
                    "aggregate": "Dif",
                    "multiAggregate": "Sum",
                }
                for c in self.components
                for ch in ENERGY_CHANNELS
            ]
            begin, end = day_bounds(now, self.timezone)
            series = await guarded(self.client.search(energy_items, begin, end))
            data.energy = latest_values(series or [], {(i["componentId"], i["channelId"]) for i in energy_items})
            add_consumption(data.energy)
        except SunnyPortalAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err

        if errors and not (data.energybalance or data.live or data.energy or data.emobility):
            raise UpdateFailed("; ".join(errors))
        return data
