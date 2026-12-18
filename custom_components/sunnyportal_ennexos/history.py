"""Daily energy history from the portal as long-term statistics, up to 10 years back.

Each daily energy channel becomes an external statistic `sunnyportal_ennexos:<component>_<name>` (kWh per day,
with a running sum), usable in statistics graphs and the Energy dashboard. Home Assistant keeps long-term
statistics without a time limit. The first run imports everything the portal has; later runs add the days
since the last stored one.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMeanType, StatisticMetaData
from homeassistant.components.recorder.statistics import async_add_external_statistics, get_last_statistics
from homeassistant.util import dt as dt_util

from .api import SunnyPortalError
from .const import DOMAIN
from .coordinator import SunnyPortalCoordinator
from .parse import CONSUMPTION_PARTS, KNOWN_CHANNELS, TOTAL_CONSUMPTION, combine_consumption, daily_rows, iso_utc

_LOGGER = logging.getLogger(__name__)
_CHUNK_DAYS = 90  # the portal limits some channels to 100 days per request
_YEARS_BACK = 10  # empty days before the plant existed are skipped


def statistic_id(component: str, channel: str) -> str:
    key = KNOWN_CHANNELS.get(channel, (channel.lower().replace(".", "_"), None))[0].removesuffix("_today")
    return f"{DOMAIN}:{component}_{key}"


class HistoryImporter:
    def __init__(self, coordinator: SunnyPortalCoordinator) -> None:
        self.coordinator = coordinator
        self._lock = asyncio.Lock()

    def _name(self, component: str, channel: str) -> str:
        c = self.coordinator
        device = c.plant.get("name") if component == c.plant_id else c.devices.get(component, {}).get("name")
        key = statistic_id(component, channel).split(":", 1)[1].split("_", 1)[1]
        return f"Sunny Portal {device or component} {key.replace('_', ' ')}"

    async def async_run(self) -> None:
        if self._lock.locked():
            return
        async with self._lock:
            try:
                await self._import()
            except SunnyPortalError as err:
                _LOGGER.warning("Sunny Portal history import stopped: %s", err)

    async def _import(self) -> None:
        c = self.coordinator
        tz = dt_util.get_time_zone(c.timezone) or dt_util.UTC
        pairs = sorted(c.data.energy) if c.data else []
        today = dt_util.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
        recorder = get_instance(c.hass)
        for component, channel in pairs:
            sid = statistic_id(component, channel)
            last = await recorder.async_add_executor_job(get_last_statistics, c.hass, 1, sid, True, {"sum"})
            after, total = None, 0.0
            if last.get(sid):
                row = last[sid][0]
                after = dt_util.utc_from_timestamp(row["start"]).astimezone(tz)
                total = row.get("sum") or 0.0
                begin = after + timedelta(days=1)
            else:
                begin = (today - timedelta(days=365 * _YEARS_BACK)).replace(hour=0)
            if begin >= today:
                continue
            metadata = StatisticMetaData(
                mean_type=StatisticMeanType.NONE,
                has_sum=True,
                name=self._name(component, channel),
                source=DOMAIN,
                statistic_id=sid,
                unit_class="energy",
                unit_of_measurement="kWh",
            )
            added = 0
            chunk_start = begin
            while chunk_start < today:
                chunk_end = min(chunk_start + timedelta(days=_CHUNK_DAYS), today)
                channels = list(CONSUMPTION_PARTS) if channel == TOTAL_CONSUMPTION else [channel]
                items = [
                    {
                        "componentId": component,
                        "channelId": ch,
                        "resolution": "OneDay",
                        "timezone": c.timezone,
                        "aggregate": "Dif",
                        "multiAggregate": "Sum",
                    }
                    for ch in channels
                ]
                answer = await c.client.search(items, iso_utc(chunk_start), iso_utc(chunk_end))
                answer = [a for a in answer if a.get("componentId") == component]
                if channel == TOTAL_CONSUMPTION:
                    values = combine_consumption(answer)
                else:
                    values = next((a.get("values") or [] for a in answer if a.get("channelId") == channel), [])
                rows = [r for r in daily_rows(values, c.timezone, after, total) if r[0] < today]
                if rows:
                    async_add_external_statistics(
                        c.hass, metadata, [StatisticData(start=s, state=v, sum=t) for s, v, t in rows]
                    )
                    after, total = rows[-1][0], rows[-1][2]
                    added += len(rows)
                chunk_start = chunk_end
            if added:
                _LOGGER.info("Sunny Portal history: %s days added to %s", added, sid)
