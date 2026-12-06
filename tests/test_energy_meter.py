"""Zählerstände lesen und Differenzen bilden."""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from custom_components.lademonitor.energy_meter import (
    measured_cost,
    measured_grid_kwh,
    measured_kwh,
    read_counter,
    read_energy_kwh,
)


async def test_read_energy_units(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.wh", "1500", {"unit_of_measurement": "Wh"})
    hass.states.async_set("sensor.mwh", "0.002", {"unit_of_measurement": "MWh"})
    hass.states.async_set("sensor.plain", "3")
    hass.states.async_set("sensor.odd", "3", {"unit_of_measurement": "kcal"})
    hass.states.async_set("sensor.unknown", "unknown", {"unit_of_measurement": "kWh"})
    assert read_energy_kwh(hass, "sensor.wh") == 1.5
    assert read_energy_kwh(hass, "sensor.mwh") == 2.0
    assert read_energy_kwh(hass, "sensor.plain") == 3.0
    assert read_energy_kwh(hass, "sensor.odd") is None
    assert read_energy_kwh(hass, "sensor.unknown") is None
    assert read_energy_kwh(hass, "sensor.missing") is None
    assert read_energy_kwh(hass, None) is None
    assert read_counter(hass, "sensor.odd") == 3.0


def test_deltas() -> None:
    assert measured_kwh(10, 20.5) == 10.5
    assert measured_kwh(None, 20) is None
    assert measured_kwh(10, None) is None
    assert measured_kwh(20, 10) is None  # zurückgesetzt
    assert measured_kwh(0, 500) is None  # unplausibel
    assert measured_kwh(10, 10) is None  # nichts gezählt
    assert measured_grid_kwh(10, 10) == 0
    assert measured_cost(1, 4.256) == 3.26
