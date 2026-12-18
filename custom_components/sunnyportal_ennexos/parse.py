"""Pure helpers (no Home Assistant imports) so they can be tested on their own."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

# Daily energy channels (Wh). Queried for every component; only pairs that return data become sensors.
ENERGY_CHANNELS = (
    "Measurement.Metering.TotWhOut.Pv",
    "Measurement.Metering.GridMs.TotWhIn",
    "Measurement.Metering.GridMs.TotWhOut",
    "Measurement.Metering.PCCMs.PlntCsmpWh",
    "Measurement.Metering.GridMs.TotWhIn.Bat",
    "Measurement.Metering.GridMs.TotWhOut.Bat",
    "Measurement.Metering.GridMs.TotWhIn.TotCsmpVirt",
)

# Pseudo channel: the portal's PlntCsmpWh only counts grid import here, so consumption is
# PV + import - export - battery charged + battery discharged (storage losses are not consumption).
TOTAL_CONSUMPTION = "Derived.TotalConsumptionWh"
CONSUMPTION_PARTS = {
    "Measurement.Metering.TotWhOut.Pv": 1,
    "Measurement.Metering.GridMs.TotWhIn": 1,
    "Measurement.Metering.GridMs.TotWhOut": -1,
    "Measurement.Metering.GridMs.TotWhIn.Bat": -1,
    "Measurement.Metering.GridMs.TotWhOut.Bat": 1,
}

# Unit for a channel group of the portal's channel list, used when a channel is not in KNOWN_CHANNELS.
GROUP_UNITS = {
    "currentDc": "A",
    "currentAc": "A",
    "currentAcBattery": "A",
    "voltageDc": "V",
    "voltageAc": "V",
    "voltageAcBattery": "V",
    "powerDc": "W",
    "powerAc": "W",
    "powerBatteryAC": "W",
    "powerConsumptionAc": "W",
    "frequencyAc": "Hz",
    "resistanceIso": "Ω",
    "temperatureBattery": "°C",
    "stateBattery": "%",
}

# channelId -> (translation key, unit). Unit None means unitless; unknown channels fall back to GROUP_UNITS.
KNOWN_CHANNELS: dict[str, tuple[str, str | None]] = {
    "Measurement.GridMs.TotW.Pv": ("pv_power", "W"),
    "Measurement.Metering.PCCMs.PlntCsmpW": ("consumption_power", "W"),
    "Measurement.Metering.PCCMs.PlntW": ("grid_connection_power", "W"),
    "Measurement.SpecificPower.Pv": ("specific_pv_power", None),
    "Measurement.Operation.WMaxLimNom": ("power_limit_nominal", None),
    "Measurement.GridMs.A.phsA": ("grid_current_l1", "A"),
    "Measurement.GridMs.A.phsB": ("grid_current_l2", "A"),
    "Measurement.GridMs.A.phsC": ("grid_current_l3", "A"),
    "Measurement.GridMs.PhV.phsA": ("grid_voltage_l1", "V"),
    "Measurement.GridMs.PhV.phsB": ("grid_voltage_l2", "V"),
    "Measurement.GridMs.PhV.phsC": ("grid_voltage_l3", "V"),
    "Measurement.GridMs.Hz": ("grid_frequency", "Hz"),
    "Measurement.DcMs.Amp[0]": ("dc_current_a", "A"),
    "Measurement.DcMs.Amp[1]": ("dc_current_b", "A"),
    "Measurement.DcMs.Vol[0]": ("dc_voltage_a", "V"),
    "Measurement.DcMs.Vol[1]": ("dc_voltage_b", "V"),
    "Measurement.DcMs.Watt[0]": ("dc_power_a", "W"),
    "Measurement.DcMs.Watt[1]": ("dc_power_b", "W"),
    "Measurement.Isolation.LeakRis": ("insulation_resistance", "Ω"),
    "Measurement.Metering.GridMs.TotWIn": ("grid_import_power", "W"),
    "Measurement.Metering.GridMs.TotWOut": ("grid_export_power", "W"),
    "Measurement.Inverter.CurWCtlNom": ("power_control_nominal", None),
    "Measurement.Operation.Dmd.WCtl": ("power_control_demand", None),
    "Setpoint.PlantControl.Inverter.WModCfg.WCtlComCfg.W": ("power_control_setpoint", None),
    "Measurement.Bat.Amp": ("battery_current", "A"),
    "Measurement.Bat.Vol": ("battery_voltage", "V"),
    "Measurement.Bat.TmpVal": ("battery_temperature", "°C"),
    "Measurement.Bat.ChaStt": ("battery_soc", "%"),
    "Measurement.Bat.Diag.ActlCapacNom": ("battery_capacity_health", "%"),
    "Measurement.Metering.GridMs.TotWIn.Bat": ("battery_charge_power", "W"),
    "Measurement.Metering.GridMs.TotWOut.Bat": ("battery_discharge_power", "W"),
    "Measurement.Metering.GridMs.TotWIn.TotCsmpVirt": ("consumer_power", "W"),
    # daily energy
    "Measurement.Metering.TotWhOut.Pv": ("pv_energy_today", "Wh"),
    "Measurement.Metering.GridMs.TotWhIn": ("grid_import_energy_today", "Wh"),
    "Measurement.Metering.GridMs.TotWhOut": ("grid_export_energy_today", "Wh"),
    "Measurement.Metering.PCCMs.PlntCsmpWh": ("consumption_energy_today", "Wh"),
    "Measurement.Metering.GridMs.TotWhIn.Bat": ("battery_charge_energy_today", "Wh"),
    "Measurement.Metering.GridMs.TotWhOut.Bat": ("battery_discharge_energy_today", "Wh"),
    "Measurement.Metering.GridMs.TotWhIn.TotCsmpVirt": ("consumer_energy_today", "Wh"),
    TOTAL_CONSUMPTION: ("total_consumption_energy_today", "Wh"),
}


def channel_meta(channel_id: str, group: str | None) -> tuple[str | None, str | None]:
    """Return (translation key or None, unit) for a channel."""
    if channel_id in KNOWN_CHANNELS:
        return KNOWN_CHANNELS[channel_id]
    return None, GROUP_UNITS.get(group or "")


def channel_pairs(channels: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """Flatten the portal channel list to sorted (component_id, channel_id, group) triples."""
    pairs = {
        (str(comp), ch["channelId"], group.get("group", ""))
        for group in channels
        for ch in group.get("channels", [])
        for comp in ch.get("components", [])
    }
    return sorted(pairs)


def latest_values(series: list[dict[str, Any]], wanted: set[tuple[str, str]]) -> dict[tuple[str, str], float]:
    """Last non-null value per (component, channel) of a /measurements/search answer, wanted pairs only."""
    result: dict[tuple[str, str], float] = {}
    for item in series:
        key = (str(item.get("componentId")), item.get("channelId"))
        if key not in wanted:
            continue
        values = [v["value"] for v in item.get("values") or [] if v.get("value") is not None]
        if values:
            result[key] = values[-1]
    return result


def iso_utc(moment: datetime) -> str:
    return moment.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def day_bounds(now: datetime, timezone: str) -> tuple[str, str]:
    """Start and end of the plant's local day as portal timestamps (the OneDay query needs day bounds)."""
    local = now.astimezone(ZoneInfo(timezone))
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    end = (start + timedelta(days=1, hours=2)).replace(hour=0)  # next midnight, DST-safe
    return iso_utc(start), iso_utc(end)


def ev_chargers(devices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [d for d in devices if "EVehicle" in (d.get("consumerTypes") or []) and not d.get("deactivatedAt")]


def daily_rows(series: list[dict[str, Any]], timezone: str, after: datetime | None, start_sum: float):
    """Turn a OneDay/Dif answer (Wh per day) into (day start, kWh, running sum kWh) rows.

    The portal labels each day with its end (local midnight of the next day), so the day starts
    one local day earlier. Days at or before `after` (already stored) and empty days are skipped.
    """
    tz = ZoneInfo(timezone)
    total = start_sum
    rows = []
    for v in sorted(series, key=lambda v: v["time"]):
        if v.get("value") is None:
            continue
        end = datetime.fromisoformat(v["time"].replace("Z", "+00:00")).astimezone(tz)
        start = (end - timedelta(hours=12)).replace(hour=0, minute=0, second=0, microsecond=0)
        if after is not None and start <= after:
            continue
        kwh = v["value"] / 1000
        total += kwh
        rows.append((start, kwh, round(total, 3)))
    return rows


def add_consumption(energy: dict[tuple[str, str], float]) -> None:
    """Add the derived consumption for every component that has all parts."""
    for comp in {c for c, _ in energy}:
        parts = [energy.get((comp, ch)) for ch in CONSUMPTION_PARTS]
        if None not in parts:
            energy[(comp, TOTAL_CONSUMPTION)] = sum(s * v for s, v in zip(CONSUMPTION_PARTS.values(), parts))


def combine_consumption(series: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per-time consumption from a search answer with all parts; times missing a part are dropped."""
    by_time: dict[str, dict[str, float]] = {}
    for s in series:
        for v in s.get("values") or []:
            if v.get("value") is not None and s.get("channelId") in CONSUMPTION_PARTS:
                by_time.setdefault(v["time"], {})[s["channelId"]] = v["value"]
    return [
        {"time": t, "value": sum(CONSUMPTION_PARTS[ch] * x for ch, x in vals.items())}
        for t, vals in by_time.items()
        if len(vals) == len(CONSUMPTION_PARTS)
    ]
