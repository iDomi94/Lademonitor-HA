"""Sensor-Plattform für Lademonitor - ein HA-Device pro Fahrzeug, Werte aus
GET /api/stats/summary (siehe schemas.StatsSummary im Server-Repo)."""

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
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import LademonitorCoordinator

# Alle Sensoren lesen aus dem Coordinator, keine eigenen Abrufe.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class LademonitorSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any] = lambda data: None
    extra_attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


def _monthly_attrs(*fields: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Baut eine extra_attrs_fn, die aus StatsSummary.monthly (siehe
    schemas.MonthlyStat im Server-Repo) pro Monat nur die angegebenen Felder
    herauszieht - Rohdaten sind schon per Coordinator da (GET
    /api/stats/summary liefert monthly/by_provider ohnehin mit), nur
    sensor.py hat das bisher verworfen."""

    def _fn(data: dict[str, Any]) -> dict[str, Any]:
        return {
            "monthly": [
                {"month": month["month"], **{field: month.get(field) for field in fields}}
                for month in data.get("monthly", [])
            ]
        }

    return _fn


def _grouped_by_provider(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Port derselben Anbieter-Gruppierung, die Web-UI (buildProviderBuckets
    in backend/app/templates/index.html), iOS-App (ProviderPieChartsSection
    in DashboardView.swift) und Android-App (providerEntries in
    DashboardScreen.kt) jede für sich reimplementieren: Top 5 NAMED
    Anbieter, alles ab Platz 6 UND "Ohne Anbieter" (unabhängig von dessen
    Größe) landet gemeinsam in einem "Andere"-Posten - by_provider kommt
    vom Server bereits absteigend nach kWh sortiert (siehe
    Lademonitor-Server/CLAUDE.md), daher hier kein eigenes Sortieren nötig.
    Zentral hier statt ein viertes Mal in Dashboard-YAML nachgebaut, damit
    z.B. eine Lovelace-Karte nur noch stumpf `by_provider[i]` lesen muss."""
    by_provider = data.get("by_provider", [])
    named = [p for p in by_provider if p.get("provider_name") != "Ohne Anbieter"]
    unnamed = [p for p in by_provider if p.get("provider_name") == "Ohne Anbieter"]
    top = named[:5]
    rest = named[5:] + unnamed
    grouped = list(top)
    if rest:
        grouped.append(
            {
                "provider_name": "Andere",
                "total_kwh": sum(p.get("total_kwh", 0) for p in rest),
                "total_cost": sum(p.get("total_cost", 0) for p in rest),
            }
        )
    return grouped


def _by_provider_attrs(field: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Analog zu _monthly_attrs, aber für die (schon auf Top-5-+-Andere
    gruppierte) StatsSummary.by_provider (schemas.ProviderStat)."""

    def _fn(data: dict[str, Any]) -> dict[str, Any]:
        return {
            "by_provider": [
                {"provider_name": provider["provider_name"], field: provider.get(field)}
                for provider in _grouped_by_provider(data)
            ]
        }

    return _fn


def _combine_attrs(*fns: Callable[[dict[str, Any]], dict[str, Any]]) -> Callable[[dict[str, Any]], dict[str, Any]]:
    def _fn(data: dict[str, Any]) -> dict[str, Any]:
        combined: dict[str, Any] = {}
        for fn in fns:
            combined.update(fn(data))
        return combined

    return _fn


# Feldnamen entsprechen 1:1 schemas.StatsSummary im Server-Repo. Kein
# device_class=MONETARY-Unit-Zwang auf "€" - der Server kennt keine Währung,
# das Projekt ist auf den deutschsprachigen/EUR-Kontext des Nutzers
# zugeschnitten (siehe README des Server-Repos).
# total_cost/total_kwh sind Summen und brauchen state_class TOTAL - MONETARY
# erlaubt nichts anderes, und TOTAL_INCREASING wuerde jedes Loeschen oder
# Korrigieren eines Ladevorgangs (Summe sinkt) als Zaehlerreset werten.
SENSOR_DESCRIPTIONS: tuple[LademonitorSensorDescription, ...] = (
    LademonitorSensorDescription(
        key="total_cost",
        translation_key="total_cost",
        native_unit_of_measurement="€",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda data: data.get("total_cost"),
        extra_attrs_fn=_combine_attrs(
            _monthly_attrs("total_cost"), _by_provider_attrs("total_cost")
        ),
    ),
    LademonitorSensorDescription(
        key="total_kwh",
        translation_key="total_kwh",
        native_unit_of_measurement="kWh",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda data: data.get("total_kwh"),
        extra_attrs_fn=_combine_attrs(
            _monthly_attrs("total_kwh"), _by_provider_attrs("total_kwh")
        ),
    ),
    LademonitorSensorDescription(
        key="avg_price_per_kwh",
        translation_key="avg_price_per_kwh",
        native_unit_of_measurement="€/kWh",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.get("avg_price_per_kwh"),
    ),
    LademonitorSensorDescription(
        key="avg_consumption_kwh_per_100km",
        translation_key="avg_consumption_kwh_per_100km",
        native_unit_of_measurement="kWh/100km",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.get("avg_consumption_kwh_per_100km"),
        extra_attrs_fn=_monthly_attrs("avg_consumption_kwh_per_100km"),
    ),
    LademonitorSensorDescription(
        key="price_per_100km",
        translation_key="price_per_100km",
        native_unit_of_measurement="€/100km",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.get("price_per_100km"),
    ),
    LademonitorSensorDescription(
        key="total_km_driven",
        translation_key="total_km_driven",
        native_unit_of_measurement="km",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.get("total_km_driven"),
    ),
    LademonitorSensorDescription(
        key="ac_share_pct",
        translation_key="ac_share_pct",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.get("ac_share_pct"),
        extra_attrs_fn=lambda data: {"ac_kwh": data.get("ac_kwh")},
    ),
    LademonitorSensorDescription(
        key="dc_share_pct",
        translation_key="dc_share_pct",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.get("dc_share_pct"),
        extra_attrs_fn=lambda data: {"dc_kwh": data.get("dc_kwh")},
    ),
    LademonitorSensorDescription(
        key="total_sessions",
        translation_key="total_sessions",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.get("total_sessions"),
        extra_attrs_fn=_monthly_attrs("session_count"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    stored = hass.data[DOMAIN][entry.entry_id]
    coordinator: LademonitorCoordinator = stored["coordinator"]
    vehicles: list[dict[str, Any]] = stored["vehicles"]

    async_add_entities(
        LademonitorSensor(coordinator, vehicle, description)
        for vehicle in vehicles
        for description in SENSOR_DESCRIPTIONS
    )


class LademonitorSensor(CoordinatorEntity[LademonitorCoordinator], SensorEntity):
    entity_description: LademonitorSensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: LademonitorCoordinator,
        vehicle: dict[str, Any],
        description: LademonitorSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._vehicle_id = vehicle["id"]
        self._attr_unique_id = f"{vehicle['id']}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, vehicle["id"])},
            name=vehicle["name"],
            manufacturer=vehicle.get("brand"),
            model=vehicle.get("model"),
        )

    @property
    def native_value(self) -> Any:
        vehicle_data = self.coordinator.data.get(self._vehicle_id)
        if not vehicle_data:
            return None
        return self.entity_description.value_fn(vehicle_data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.extra_attrs_fn is None:
            return None
        vehicle_data = self.coordinator.data.get(self._vehicle_id)
        if not vehicle_data:
            return None
        return self.entity_description.extra_attrs_fn(vehicle_data)
