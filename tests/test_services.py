"""Aktionen: Ladebeginn/-ende, Zwischenstand, Einzel-Push, Fehlerwege."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.lademonitor.api import LademonitorApiError, LademonitorConnectionError
from custom_components.lademonitor.const import DOMAIN, EVENT_PUSH_FAILED

from .conftest import setup_entry


async def _call(hass: HomeAssistant, service: str, data: dict, response: bool = False):
    return await hass.services.async_call(
        DOMAIN, service, data, blocking=True, return_response=response
    )


async def _notifications(hass: HomeAssistant) -> dict:
    return hass.data.get("persistent_notification", {})


async def test_begin_update_end(hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry) -> None:
    await setup_entry(hass, entry)
    hass.states.async_set("sensor.wallbox", "100.0", {"unit_of_measurement": "kWh"})
    hass.states.async_set("sensor.netz", "50.0", {"unit_of_measurement": "kWh"})
    hass.states.async_set("sensor.kosten", "10.0", {"unit_of_measurement": "EUR"})

    await _call(
        hass,
        "begin_charging_session",
        {
            "vehicle_external_id": "enyaq",
            "soc_start": 20,
            "charging_type": "ac",
            "outside_temp_c": 5.5,
            "energy_sensor": "sensor.wallbox",
            "grid_energy_sensor": "sensor.netz",
            "cost_sensor": "sensor.kosten",
            "latitude": 48.8,
            "longitude": 9.0,
            "unbekannt": 1,
        },
    )
    await hass.async_block_till_done()
    active = client.async_report_active_session.call_args.args[0]
    assert active["soc_start"] == 20 and active["latitude"] == 48.8

    hass.states.async_set("sensor.wallbox", "110.0", {"unit_of_measurement": "kWh"})
    await _call(hass, "update_charging_session", {"vehicle_external_id": "enyaq", "soc_current": 40})
    assert client.async_report_active_session.call_args.args[0]["energy_kwh"] == 10.0

    hass.states.async_set("sensor.wallbox", "130.0", {"unit_of_measurement": "kWh"})
    hass.states.async_set("sensor.netz", "60.0", {"unit_of_measurement": "kWh"})
    hass.states.async_set("sensor.kosten", "13.0", {"unit_of_measurement": "EUR"})
    payload = await _call(
        hass,
        "end_charging_session",
        {"vehicle_external_id": "enyaq", "soc_end": 80, "odometer_km": 12345},
        response=True,
    )
    assert payload["soc_start"] == 20
    assert payload["soc_end"] == 80
    assert payload["energy_kwh"] == 30.0
    assert payload["energy_meter"] == "charger"
    assert payload["grid_energy_kwh"] == 10.0
    assert payload["price_total"] == 3.0
    assert payload["outside_temp_c"] == 5.5
    client.async_push_charging_session.assert_awaited_once()
    assert entry.runtime_data.session_store.get("enyaq") is None


async def test_update_without_begin_does_nothing(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry
) -> None:
    await setup_entry(hass, entry)
    await _call(hass, "update_charging_session", {"vehicle_external_id": "enyaq", "soc_current": 40})
    client.async_report_active_session.assert_not_awaited()


async def test_report_active_failure_is_quiet(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry
) -> None:
    await setup_entry(hass, entry)
    client.async_report_active_session.side_effect = LademonitorConnectionError("down")
    await _call(hass, "begin_charging_session", {"vehicle_external_id": "enyaq", "soc_start": 20})
    await hass.async_block_till_done()
    assert entry.runtime_data.session_store.get("enyaq") is not None


async def test_end_without_begin_raises_and_creates_issue(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry
) -> None:
    await setup_entry(hass, entry)
    events = async_capture_events(hass, EVENT_PUSH_FAILED)
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, "end_charging_session", {"vehicle_external_id": "enyaq", "soc_end": 80})
    assert err.value.translation_key == "no_pending_session"
    assert ir.async_get(hass).async_get_issue(DOMAIN, "push_failed_enyaq") is not None
    assert events[0].data["vehicle_external_id"] == "enyaq"


async def test_push_charging_session(hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry) -> None:
    await setup_entry(hass, entry)
    await _call(
        hass,
        "push_charging_session",
        {
            "vehicle_external_id": "enyaq",
            "external_session_id": "x1",
            "start_time": "2026-12-01T10:00:00+01:00",
            "soc_end": None,
            "grid_energy_kwh": "unknown",
            "price_total": -3,
        },
    )
    payload = client.async_push_charging_session.call_args.args[0]
    assert payload == {
        "vehicle_external_id": "enyaq",
        "external_session_id": "x1",
        "start_time": "2026-12-01T10:00:00+01:00",
    }


async def test_invalid_input(hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry) -> None:
    await setup_entry(hass, entry)
    with pytest.raises(ServiceValidationError) as err:
        await _call(
            hass,
            "push_charging_session",
            {"vehicle_external_id": "enyaq", "external_session_id": "x1", "start_time": "s", "soc_end": "viel"},
        )
    assert err.value.translation_key == "invalid_input"
    client.async_push_charging_session.assert_not_awaited()


async def test_not_loaded(hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry) -> None:
    await setup_entry(hass, entry)
    await hass.config_entries.async_unload(entry.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "begin_charging_session", {"vehicle_external_id": "enyaq"})
    assert err.value.translation_key == "not_loaded"


async def test_rejected_push_keeps_session_and_creates_issue(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry
) -> None:
    await setup_entry(hass, entry)
    await _call(hass, "begin_charging_session", {"vehicle_external_id": "enyaq", "soc_start": 20})
    client.async_push_charging_session.side_effect = LademonitorApiError("HTTP 404: weg", 404)
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, "end_charging_session", {"vehicle_external_id": "enyaq", "soc_end": 80})
    assert err.value.translation_key == "push_failed"
    assert entry.runtime_data.session_store.get("enyaq") is not None
    assert entry.runtime_data.failed_pushes.items == []
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "push_failed_enyaq")
    assert "abgelehnt" in issue.translation_placeholders["error"]

    # Nach der Korrektur: erneuter Aufruf, Hinweis verschwindet.
    client.async_push_charging_session.side_effect = None
    await _call(hass, "end_charging_session", {"vehicle_external_id": "enyaq", "soc_end": 80})
    assert ir.async_get(hass).async_get_issue(DOMAIN, "push_failed_enyaq") is None


async def test_temporary_failure_is_queued_and_retried(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    await setup_entry(hass, entry)
    await _call(hass, "begin_charging_session", {"vehicle_external_id": "enyaq", "soc_start": 20})
    client.async_push_charging_session.side_effect = LademonitorConnectionError("down")
    with pytest.raises(HomeAssistantError):
        await _call(hass, "end_charging_session", {"vehicle_external_id": "enyaq", "soc_end": 80})
    runtime = entry.runtime_data
    assert len(runtime.failed_pushes.items) == 1
    assert runtime.session_store.get("enyaq") is None
    assert ir.async_get(hass).async_get_issue(DOMAIN, "push_failed_enyaq") is None

    # Server noch weg: bleibt in der Warteschlange.
    freezer.tick(timedelta(minutes=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(runtime.failed_pushes.items) == 1

    client.async_push_charging_session.side_effect = None
    freezer.tick(timedelta(minutes=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert runtime.failed_pushes.items == []


async def test_retry_with_final_failure_creates_issue(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    await setup_entry(hass, entry)
    client.async_push_charging_session.side_effect = LademonitorApiError("HTTP 503: db", 503)
    push = {"vehicle_external_id": "enyaq", "external_session_id": "x1", "start_time": "s"}
    with pytest.raises(HomeAssistantError):
        await _call(hass, "push_charging_session", push)
    client.async_push_charging_session.side_effect = LademonitorApiError("HTTP 422: kaputt", 422)
    freezer.tick(timedelta(minutes=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert entry.runtime_data.failed_pushes.items == []
    assert ir.async_get(hass).async_get_issue(DOMAIN, "push_failed_enyaq") is not None


async def test_success_sends_waiting_pushes(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry
) -> None:
    await setup_entry(hass, entry)
    client.async_push_charging_session.side_effect = LademonitorConnectionError("down")
    with pytest.raises(HomeAssistantError):
        await _call(
            hass,
            "push_charging_session",
            {"vehicle_external_id": "enyaq", "external_session_id": "x1", "start_time": "s"},
        )
    client.async_push_charging_session.side_effect = None
    await _call(
        hass,
        "push_charging_session",
        {"vehicle_external_id": "id3", "external_session_id": "x2", "start_time": "s"},
    )
    await hass.async_block_till_done()
    assert entry.runtime_data.failed_pushes.items == []


async def test_unexpected_error(hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry) -> None:
    await setup_entry(hass, entry)
    client.async_push_charging_session.side_effect = RuntimeError("boom")
    with pytest.raises(HomeAssistantError) as err:
        await _call(
            hass,
            "push_charging_session",
            {"vehicle_external_id": "enyaq", "external_session_id": "x1", "start_time": "s"},
        )
    assert "Unerwarteter Fehler" in err.value.translation_placeholders["error"]


async def test_queue_retried_after_restart(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry, hass_storage: dict
) -> None:
    hass_storage[f"lademonitor_{entry.entry_id}_failed_pushes"] = {
        "version": 1,
        "key": f"lademonitor_{entry.entry_id}_failed_pushes",
        "data": [{"vehicle_external_id": "enyaq", "external_session_id": "x1", "start_time": "s"}],
    }
    await setup_entry(hass, entry)
    await hass.async_block_till_done()
    client.async_push_charging_session.assert_awaited_once()
    assert entry.runtime_data.failed_pushes.items == []


async def test_multiple_accounts_pick_owner(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry
) -> None:
    await setup_entry(hass, entry)
    second = MockConfigEntry(
        domain=DOMAIN,
        unique_id="http://other::x",
        data={**entry.data, "username": "x"},
    )
    client.async_get_vehicles.return_value = [{"id": "veh-9", "external_id": "id3", "name": "ID.3"}]
    await setup_entry(hass, second)
    await _call(hass, "begin_charging_session", {"vehicle_external_id": "enyaq", "soc_start": 1})
    assert entry.runtime_data.session_store.get("enyaq") is not None
    assert second.runtime_data.session_store.get("enyaq") is None


async def test_optional_sensors_never_break_the_push(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry
) -> None:
    await setup_entry(hass, entry)
    await _call(
        hass,
        "begin_charging_session",
        {"vehicle_external_id": "enyaq", "soc_start": 20, "energy_sensor": "", "cost_sensor": "kein sensor"},
    )
    payload = await _call(
        hass,
        "end_charging_session",
        {
            "vehicle_external_id": "enyaq",
            "soc_end": 80,
            "grid_energy_kwh": "abc",
            "price_total": "",
            "energy_kwh": 12.5,
        },
        response=True,
    )
    assert payload["energy_kwh"] == 12.5
    assert "price_total" not in payload and "grid_energy_kwh" not in payload


async def test_end_sends_charge_curve_but_not_in_response(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry
) -> None:
    from unittest.mock import patch

    from custom_components.lademonitor import services

    await setup_entry(hass, entry)
    await _call(
        hass,
        "begin_charging_session",
        {"vehicle_external_id": "enyaq", "soc_start": 20, "power_sensor": "sensor.power",
         "soc_sensor": "sensor.soc"},
    )
    curve = [
        {"t": "2026-12-01T10:00:00+00:00", "power_kw": 11.0, "soc": 20},
        {"t": "2026-12-01T11:00:00+00:00", "power_kw": 11.0, "soc": 35},
    ]
    calls = []

    async def _fake_curve(hass, power, soc, start, end):
        calls.append((power, soc))
        return curve

    with patch.object(services, "async_charge_curve", _fake_curve):
        payload = await _call(
            hass, "end_charging_session", {"vehicle_external_id": "enyaq", "soc_end": 80}, response=True
        )
    assert calls == [("sensor.power", "sensor.soc")]
    assert "curve" not in payload
    sent = client.async_push_charging_session.call_args.args[0]
    assert sent["curve"] == curve
