"""Tests for the pure helpers, with answers shaped like the portal's (IDs are made up)."""

import importlib.util
import pathlib
from datetime import datetime, timezone

_spec = importlib.util.spec_from_file_location(
    "parse", pathlib.Path(__file__).parents[1] / "custom_components/sunnyportal_ennexos/parse.py"
)
parse = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(parse)

CHANNELS = [
    {
        "group": "powerAc",
        "channels": [
            {"channelId": "Measurement.GridMs.TotW.Pv", "components": ["100", "101"]},
            {"channelId": "Measurement.Metering.GridMs.TotWIn", "components": ["102"]},
        ],
    },
    {"group": "voltageAc", "channels": [{"channelId": "Measurement.Unknown.Vol", "components": ["101"]}]},
]


def test_channel_pairs_flattens_and_sorts():
    assert parse.channel_pairs(CHANNELS) == [
        ("100", "Measurement.GridMs.TotW.Pv", "powerAc"),
        ("101", "Measurement.GridMs.TotW.Pv", "powerAc"),
        ("101", "Measurement.Unknown.Vol", "voltageAc"),
        ("102", "Measurement.Metering.GridMs.TotWIn", "powerAc"),
    ]


def test_latest_values_takes_last_non_null_of_wanted_pairs():
    series = [
        {"componentId": "101", "channelId": "Measurement.GridMs.TotW.Pv",
         "values": [{"time": "t1", "value": 5}, {"time": "t2", "value": 7}, {"time": "t3", "value": None}]},
        {"componentId": "999", "channelId": "Measurement.GridMs.TotW.Pv", "values": [{"time": "t1", "value": 1}]},
        {"componentId": "102", "channelId": "Measurement.Metering.GridMs.TotWIn", "values": []},
        {"componentId": "100", "channelId": "Measurement.GridMs.TotW.Pv", "values": None},
    ]
    wanted = {("101", "Measurement.GridMs.TotW.Pv"), ("102", "Measurement.Metering.GridMs.TotWIn"),
              ("100", "Measurement.GridMs.TotW.Pv")}
    assert parse.latest_values(series, wanted) == {("101", "Measurement.GridMs.TotW.Pv"): 7}


def test_channel_meta_known_and_fallback():
    assert parse.channel_meta("Measurement.Bat.ChaStt", "stateBattery") == ("battery_soc", "%")
    assert parse.channel_meta("Measurement.Unknown.Vol", "voltageAc") == (None, "V")
    assert parse.channel_meta("Measurement.Unknown.X", "somethingNew") == (None, None)


def test_day_bounds_winter_and_summer():
    assert parse.day_bounds(datetime(2026, 12, 18, 8, 0, tzinfo=timezone.utc), "Europe/Berlin") == (
        "2026-12-17T23:00:00.000Z", "2026-12-18T23:00:00.000Z")
    assert parse.day_bounds(datetime(2026, 7, 1, 23, 30, tzinfo=timezone.utc), "Europe/Berlin") == (
        "2026-07-01T22:00:00.000Z", "2026-07-02T22:00:00.000Z")
    # day of the switch to summer time has 23 hours
    assert parse.day_bounds(datetime(2026, 3, 29, 12, 0, tzinfo=timezone.utc), "Europe/Berlin") == (
        "2026-03-28T23:00:00.000Z", "2026-03-29T22:00:00.000Z")


def test_ev_chargers_skips_others_and_deactivated():
    devices = [
        {"deviceId": "1", "consumerTypes": ["EVehicle"], "deactivatedAt": None},
        {"deviceId": "2", "consumerTypes": ["EVehicle"], "deactivatedAt": "2025-01-01"},
        {"deviceId": "3", "consumerTypes": None},
    ]
    assert [d["deviceId"] for d in parse.ev_chargers(devices)] == ["1"]


def test_every_known_key_is_translated():
    import json
    base = pathlib.Path(__file__).parents[1] / "custom_components/sunnyportal_ennexos"
    for lang in ("en", "de"):
        names = json.loads((base / f"translations/{lang}.json").read_text())["entity"]["sensor"]
        assert {k for k, _ in parse.KNOWN_CHANNELS.values()} <= names.keys()


def test_daily_rows_uses_day_start_and_running_sum():
    values = [
        {"time": "2026-12-17T23:00:00Z", "value": 2000},  # day 17.12. (labelled with its end)
        {"time": "2026-12-16T23:00:00Z", "value": 1000},
        {"time": "2026-12-18T23:00:00Z", "value": None},
    ]
    rows = parse.daily_rows(values, "Europe/Berlin", None, 10.0)
    assert [(r[0].isoformat(), r[1], r[2]) for r in rows] == [
        ("2026-12-16T00:00:00+01:00", 1.0, 11.0),
        ("2026-12-17T00:00:00+01:00", 2.0, 13.0),
    ]
    after = rows[0][0]
    assert [r[2] for r in parse.daily_rows(values, "Europe/Berlin", after, 11.0)] == [13.0]


def test_consumption_is_pv_plus_import_minus_export_minus_storage_losses():
    pv, imp, exp, chg, dis = parse.CONSUMPTION_PARTS
    energy = {("1", pv): 500, ("1", imp): 300, ("1", exp): 200, ("1", chg): 100, ("1", dis): 80, ("2", imp): 9}
    parse.add_consumption(energy)
    assert energy[("1", parse.TOTAL_CONSUMPTION)] == 580
    assert ("2", parse.TOTAL_CONSUMPTION) not in energy
    series = [
        {"channelId": pv, "values": [{"time": "a", "value": 500}, {"time": "b", "value": 1}]},
        {"channelId": imp, "values": [{"time": "a", "value": 300}, {"time": "b", "value": None}]},
        {"channelId": exp, "values": [{"time": "a", "value": 200}, {"time": "b", "value": 0}]},
        {"channelId": chg, "values": [{"time": "a", "value": 100}, {"time": "b", "value": 0}]},
        {"channelId": dis, "values": [{"time": "a", "value": 80}, {"time": "b", "value": 0}]},
    ]
    assert parse.combine_consumption(series) == [{"time": "a", "value": 580}]
