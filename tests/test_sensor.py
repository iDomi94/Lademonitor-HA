"""Sensoren: Werte, Attribute, Verfügbarkeit, neue und gelöschte Fahrzeuge."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.lademonitor.api import LademonitorConnectionError
from custom_components.lademonitor.const import DOMAIN

from .conftest import STATS, VEHICLE, setup_entry


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(minutes=16))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_values_and_attributes(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry
) -> None:
    await setup_entry(hass, entry)
    state = hass.states.get("sensor.enyaq_total_cost")
    assert state.state == "123.45"
    assert state.attributes["monthly"] == [{"month": "2026-11", "total_cost": 50.0}]
    providers = state.attributes["by_provider"]
    assert [p["provider_name"] for p in providers] == ["P0", "P1", "P2", "P3", "P4", "Andere"]
    assert providers[-1]["total_cost"] == 3.5
    assert hass.states.get("sensor.enyaq_ac_share").attributes["ac_kwh"] == 365.4
    assert hass.states.get("sensor.enyaq_dc_share").attributes["dc_kwh"] == 91.3
    assert hass.states.get("sensor.enyaq_charging_sessions").state == "12"
    assert hass.states.get("sensor.enyaq_average_price_per_kwh").attributes.get("monthly") is None

    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "veh-1")})
    assert device.name == "Enyaq"
    assert device.manufacturer == "Škoda"


async def test_unavailable_when_server_down(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    await setup_entry(hass, entry)
    client.async_get_vehicles.side_effect = LademonitorConnectionError("down")
    await _tick(hass, freezer)
    assert hass.states.get("sensor.enyaq_total_cost").state == STATE_UNAVAILABLE

    client.async_get_vehicles.side_effect = None
    await _tick(hass, freezer)
    assert hass.states.get("sensor.enyaq_total_cost").state == "123.45"


async def test_vehicle_added_and_removed(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    await setup_entry(hass, entry)
    second = {"id": "veh-2", "external_id": "id3", "name": "ID.3"}
    client.async_get_vehicles.return_value = [dict(VEHICLE), second]
    await _tick(hass, freezer)
    assert hass.states.get("sensor.id_3_total_cost").state == str(STATS["total_cost"])

    client.async_get_vehicles.return_value = [second]
    await _tick(hass, freezer)
    registry = dr.async_get(hass)
    assert registry.async_get_device(identifiers={(DOMAIN, "veh-1")}) is None
    assert registry.async_get_device(identifiers={(DOMAIN, "veh-2")}) is not None
    assert hass.states.get("sensor.enyaq_total_cost") is None
