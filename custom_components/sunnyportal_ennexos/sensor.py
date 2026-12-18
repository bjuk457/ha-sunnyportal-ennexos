"""Sensors: live widgets, every channel of the portal's channel list, and daily energy."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import PortalData, SunnyPortalCoordinator
from .parse import channel_meta, ev_chargers

_DEVICE_CLASS_BY_UNIT = {
    "W": SensorDeviceClass.POWER,
    "Wh": SensorDeviceClass.ENERGY,
    "A": SensorDeviceClass.CURRENT,
    "V": SensorDeviceClass.VOLTAGE,
    "Hz": SensorDeviceClass.FREQUENCY,
    "°C": SensorDeviceClass.TEMPERATURE,
}


@dataclass(frozen=True, kw_only=True)
class WidgetDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]


def _power(key: str, field: str) -> WidgetDescription:
    return WidgetDescription(
        key=key,
        translation_key=key,
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get(field),
    )


def _rate(key: str, field: str) -> WidgetDescription:
    return WidgetDescription(
        key=key,
        translation_key=key,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: None if d.get(field) is None else d[field] * 100,
    )


def _timestamp(value: Any):
    return dt_util.parse_datetime(value) if isinstance(value, str) else None


ENERGYBALANCE: tuple[WidgetDescription, ...] = (
    _power("live_pv_power", "pvGeneration"),
    _power("live_grid_import_power", "externalConsumption"),
    _power("live_grid_export_power", "feedIn"),
    _power("live_consumption_power", "totalConsumption"),
    _power("live_direct_consumption_power", "directConsumption"),
    _power("live_battery_charge_power", "batteryCharging"),
    _power("live_battery_discharge_power", "batteryDischarging"),
    WidgetDescription(
        key="live_battery_soc",
        translation_key="live_battery_soc",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.get("batteryStateOfCharge"),
    ),
    _rate("autarky_rate", "autarkyRate"),
    _rate("self_consumption_rate", "selfConsumptionRate"),
)

BATTERY: tuple[WidgetDescription, ...] = (_power("live_battery_power", "batteryPower"),)

EMOBILITY: tuple[WidgetDescription, ...] = (
    _power("charging_power", "power"),
    WidgetDescription(
        key="session_energy",
        translation_key="session_energy",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        suggested_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.get("sessionEnergy"),
    ),
    WidgetDescription(key="charge_status", translation_key="charge_status", value_fn=lambda d: d.get("chargeStatus")),
    WidgetDescription(key="evse_status", translation_key="evse_status", value_fn=lambda d: d.get("evseStatus")),
    WidgetDescription(key="ev_status", translation_key="ev_status", value_fn=lambda d: d.get("evStatus")),
    WidgetDescription(
        key="last_contact",
        translation_key="last_contact",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: _timestamp(d.get("lastContact")),
    ),
    WidgetDescription(
        key="departure_time",
        translation_key="departure_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: _timestamp(d.get("departureTime")),
    ),
    WidgetDescription(
        key="finished_time",
        translation_key="finished_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: _timestamp(d.get("finishedTime")),
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator: SunnyPortalCoordinator = entry.runtime_data
    plant = coordinator.plant_id
    entities: list[SensorEntity] = []
    entities += [WidgetSensor(coordinator, plant, d, lambda data: data.energybalance) for d in ENERGYBALANCE]
    entities += [WidgetSensor(coordinator, plant, d, lambda data: data.battery) for d in BATTERY]
    for device in ev_chargers(list(coordinator.devices.values())):
        dev_id = str(device["deviceId"])
        entities += [
            WidgetSensor(coordinator, dev_id, d, lambda data, i=dev_id: data.emobility.get(i)) for d in EMOBILITY
        ]
    known = {plant, *coordinator.devices}
    entities += [
        ChannelSensor(coordinator, comp, ch, group, energy=False)
        for comp, ch, group in coordinator.channels
        if comp in known
    ]
    entities += [
        ChannelSensor(coordinator, comp, ch, "", energy=True)
        for comp, ch in sorted(coordinator.data.energy)
        if comp in known
    ]
    async_add_entities(entities)


class PortalEntity(CoordinatorEntity[SunnyPortalCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: SunnyPortalCoordinator, component_id: str) -> None:
        super().__init__(coordinator)
        self._component_id = component_id
        if component_id == coordinator.plant_id:
            name = coordinator.plant.get("name") or component_id
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, component_id)},
                name=f"Sunny Portal {name}",
                manufacturer="SMA Solar Technology AG",
                model="Plant",
                configuration_url=f"https://ennexos.sunnyportal.com/{component_id}/dashboard",
            )
        else:
            dev = coordinator.devices.get(component_id, {})
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, component_id)},
                name=f"Sunny Portal {dev.get('name') or component_id}",
                manufacturer=dev.get("vendor"),
                model=dev.get("productNameLong") or dev.get("product"),
                sw_version=dev.get("firmwareVersion"),
                serial_number=dev.get("serial"),
                via_device=(DOMAIN, coordinator.plant_id),
                configuration_url=f"https://ennexos.sunnyportal.com/{component_id}/dashboard",
            )


class WidgetSensor(PortalEntity, SensorEntity):
    entity_description: WidgetDescription

    def __init__(self, coordinator, component_id, description: WidgetDescription, source: Callable[[PortalData], Any]):
        super().__init__(coordinator, component_id)
        self.entity_description = description
        self._source = source
        self._attr_unique_id = f"{component_id}_{description.key}"

    @property
    def native_value(self):
        data = self._source(self.coordinator.data) if self.coordinator.data else None
        return self.entity_description.value_fn(data) if data else None


class ChannelSensor(PortalEntity, SensorEntity):
    """One portal measurement channel of one component."""

    def __init__(self, coordinator, component_id: str, channel_id: str, group: str, *, energy: bool) -> None:
        super().__init__(coordinator, component_id)
        self._key = (component_id, channel_id)
        self._energy = energy
        key, unit = channel_meta(channel_id, group)
        self._attr_unique_id = f"{component_id}_{channel_id}"
        if key:
            self._attr_translation_key = key
        else:
            self._attr_name = channel_id.removeprefix("Measurement.")
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = _DEVICE_CLASS_BY_UNIT.get(unit or "")
        if key == "battery_soc":
            self._attr_device_class = SensorDeviceClass.BATTERY
        if energy:
            # Daily counter that restarts at local midnight.
            self._attr_state_class = SensorStateClass.TOTAL_INCREASING
            self._attr_suggested_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
        else:
            self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_extra_state_attributes = {"channel_id": channel_id, "component_id": component_id}

    @property
    def native_value(self):
        data = self.coordinator.data
        if not data:
            return None
        return (data.energy if self._energy else data.live).get(self._key)
