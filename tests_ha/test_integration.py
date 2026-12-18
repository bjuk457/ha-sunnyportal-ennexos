"""Config flow and setup against a running Home Assistant, with the portal client mocked (IDs are made up)."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sunnyportal_ennexos.api import SunnyPortalAuthError
from custom_components.sunnyportal_ennexos.const import DOMAIN

PLANT = "100"
START_UP = datetime.now() - timedelta(days=200)
DEVICES = [
    {"deviceId": "101", "name": "STP 20000TL-30", "product": "STP 20000TL-30", "vendor": "SMA Solar Technology AG",
     "serial": "123", "deactivatedAt": None, "consumerTypes": None},
    {"deviceId": "102", "name": "EVCharger", "product": "EVC22-3AC-10", "productNameLong": "SMA EV CHARGER 22",
     "deactivatedAt": None, "consumerTypes": ["EVehicle"]},
    {"deviceId": "103", "name": "Old", "deactivatedAt": "2024-01-01T00:00:00Z"},
]
CHANNELS = [
    {"group": "powerAc", "channels": [{"channelId": "Measurement.GridMs.TotW.Pv", "components": ["100", "101"]}]},
    {"group": "powerConsumptionAc",
     "channels": [{"channelId": "Measurement.Metering.GridMs.TotWIn.TotCsmpVirt", "components": ["102"]}]},
    {"group": "voltageAc", "channels": [{"channelId": "Measurement.Brand.New", "components": ["101"]}]},
]
WIDGETS = {
    "energybalance": {"pvGeneration": 549, "feedIn": 0, "externalConsumption": 11196, "totalConsumption": 11745,
                      "batteryCharging": 0, "batteryDischarging": 0, "batteryStateOfCharge": 0,
                      "directConsumption": 549, "autarkyRate": 0.0467, "selfConsumptionRate": 1},
    "battery": {"batteryStateOfCharge": 0, "batteryPower": 0},
    "emobility": {"power": 10825, "sessionEnergy": 17696, "chargeStatus": "InProgress", "evseStatus": 307,
                  "evStatus": 307, "lastContact": "2026-12-18T08:19:21.9576523Z", "departureTime": None},
}


def _days(begin, end):
    """One OneDay value per local day, labelled with the day's end like the portal does."""
    b = datetime.fromisoformat(begin.replace("Z", "+00:00")) + timedelta(days=1)
    e = datetime.fromisoformat(end.replace("Z", "+00:00"))
    out = []
    while b <= e:
        if b >= START_UP.astimezone():  # the plant has data from 200 days ago
            out.append({"time": b.strftime("%Y-%m-%dT%H:%M:%SZ"), "value": 1000})
        b += timedelta(days=1)
    return out


async def _search(items, begin, end):
    out = []
    for i in items:
        if i["resolution"] == "OneDay" and len({x["componentId"] for x in items}) == 1:  # history: one component per request
            out.append({"componentId": i["componentId"], "channelId": i["channelId"], "values": _days(begin, end)})
            continue
        value = None
        if i["resolution"] == "FiveMinutes" and i["componentId"] == "101" and i["channelId"].endswith("TotW.Pv"):
            value = 462
        if i["resolution"] == "FiveMinutes" and i["channelId"].endswith("TotCsmpVirt"):
            value = 10841
        if i["resolution"] == "OneDay" and i["componentId"] == "100" and i["channelId"].endswith("TotWhOut.Pv"):
            value = 167
        if i["resolution"] == "OneDay" and i["componentId"] == "100" and i["channelId"].endswith("GridMs.TotWhIn"):
            value = 33266
        if i["resolution"] == "OneDay" and i["componentId"] == "100" and i["channelId"].endswith("GridMs.TotWhOut"):
            value = 0
        if i["resolution"] == "OneDay" and i["componentId"] == "100" and i["channelId"].endswith(".Bat"):
            value = 0
        values = [{"time": "t", "value": value}] if value is not None else []
        out.append({"componentId": i["componentId"], "channelId": i["channelId"], "values": values})
    return out


@pytest.fixture
def client():
    with patch("custom_components.sunnyportal_ennexos.SunnyPortalClient", autospec=True) as cls, patch(
        "custom_components.sunnyportal_ennexos.config_flow.SunnyPortalClient", new=cls
    ):
        c = cls.return_value
        c.get_plants = AsyncMock(return_value=[{"id": PLANT, "name": "Test plant"}])
        c.get_plant = AsyncMock(return_value={"name": "Test plant", "timezone": "Europe/Berlin"})
        c.get_devices = AsyncMock(return_value=DEVICES)
        c.get_channels = AsyncMock(return_value=CHANNELS)
        c.get_widget = AsyncMock(side_effect=lambda name, comp: WIDGETS[name])
        c.search = AsyncMock(side_effect=_search)
        yield c


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    yield


async def test_config_flow_creates_entry(hass, client):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    with patch("custom_components.sunnyportal_ennexos.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"username": "a@b.c", "password": "x"}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["plant_id"] == PLANT


async def test_config_flow_bad_password(hass, client):
    client.login.side_effect = SunnyPortalAuthError("nope")
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"username": "a@b.c", "password": "x"})
    assert result["errors"] == {"base": "invalid_auth"}


async def test_setup_creates_sensors(hass, client):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=PLANT,
        data={"username": "a@b.c", "password": "x", "plant_id": PLANT, "plant_name": "Test plant"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    states = {s.entity_id: s for s in hass.states.async_all("sensor")}
    by_uid = {}
    from homeassistant.helpers import entity_registry as er
    for e in er.async_get(hass).entities.values():
        if e.platform == DOMAIN:
            by_uid[e.unique_id] = states[e.entity_id]

    assert by_uid["100_live_pv_power"].state == "549"
    assert by_uid["100_autarky_rate"].state == "4.67"
    assert by_uid["102_charging_power"].state == "10825"
    assert by_uid["102_session_energy"].state == "17.696"  # shown in kWh
    assert by_uid["102_charge_status"].state == "InProgress"
    assert by_uid["101_Measurement.GridMs.TotW.Pv"].state == "462"
    assert by_uid["100_Measurement.GridMs.TotW.Pv"].state == "unknown"
    assert by_uid["102_Measurement.Metering.GridMs.TotWIn.TotCsmpVirt"].state == "10841"
    assert by_uid["100_Measurement.Metering.TotWhOut.Pv"].state == "0.167"
    assert by_uid["100_Derived.TotalConsumptionWh"].state == "33.433"
    unknown = by_uid["101_Measurement.Brand.New"]
    assert unknown.attributes["unit_of_measurement"] == "V"
    assert "103_Measurement.GridMs.TotW.Pv" not in by_uid
    assert all(s.entity_id.startswith("sensor.sunny_portal_") for s in by_uid.values())

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_history_import_writes_daily_statistics(hass, client):
    from homeassistant.components.recorder.statistics import get_last_statistics
    from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done
    from homeassistant.components.recorder import get_instance

    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=PLANT,
        data={"username": "a@b.c", "password": "x", "plant_id": PLANT, "plant_name": "Test plant"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    await async_wait_recording_done(hass)

    sid = "sunnyportal_ennexos:100_pv_energy"
    last = await get_instance(hass).async_add_executor_job(get_last_statistics, hass, 1, sid, True, {"sum", "state"})
    row = last[sid][0]
    assert row["state"] == 1.0
    from homeassistant.components.recorder.statistics import get_metadata
    meta = await get_instance(hass).async_add_executor_job(get_metadata, hass)
    assert meta[sid][1]["name"] == "Sunny Portal Test plant pv energy"
    days = round(row["sum"])
    assert 195 <= days <= 201  # one kWh per day since start-up, up to yesterday
    yesterday = datetime.now(ZoneInfo("Europe/Berlin")).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    assert abs(row["start"] - yesterday.timestamp()) < 3600

    cid = "sunnyportal_ennexos:100_total_consumption_energy"
    cons = await get_instance(hass).async_add_executor_job(get_last_statistics, hass, 1, cid, True, {"state"})
    assert cons[cid][0]["state"] == 1.0  # 1 + 1 - 1 - 1 + 1 kWh

    # a second run adds nothing new
    from custom_components.sunnyportal_ennexos.history import HistoryImporter
    await HistoryImporter(entry.runtime_data).async_run()
    await async_wait_recording_done(hass)
    last2 = await get_instance(hass).async_add_executor_job(get_last_statistics, hass, 1, sid, True, {"sum"})
    assert last2[sid][0]["sum"] == row["sum"]
    assert await hass.config_entries.async_unload(entry.entry_id)
