"""Werte vor dem Einstecken aus dem Verlauf (ohne echten Recorder)."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import patch

from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util

from custom_components.lademonitor import history

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=dt_util.UTC)


def _state(value: str, minutes_ago: float, unit: str | None = None) -> State:
    at = NOW - timedelta(minutes=minutes_ago)
    attrs = {"unit_of_measurement": unit} if unit else {}
    return State("sensor.x", value, attrs, last_changed=at, last_updated=at, last_reported=at)


def _patch(states: list[State]):
    async def _fake(*args, **kwargs):
        return states

    return patch.object(history, "_async_states", _fake)


async def test_soc_before(hass: HomeAssistant) -> None:
    with _patch([_state("30", 1), _state("unknown", 10), _state("8", 20)]):
        soc, at = await history.async_soc_before(hass, "sensor.x", NOW)
    assert soc == 8
    assert at == NOW - timedelta(minutes=20)


async def test_soc_before_nothing_swallowed(hass: HomeAssistant) -> None:
    assert await history.async_soc_before(hass, None, NOW) is None
    with _patch([_state("30", 30), _state("8", 60)]):
        assert await history.async_soc_before(hass, "sensor.x", NOW) is None
    with _patch([_state("unavailable", 1)]):
        assert await history.async_soc_before(hass, "sensor.x", NOW) is None
    with _patch([_state("30", 1), _state("200", 20)]):
        assert await history.async_soc_before(hass, "sensor.x", NOW) is None


async def test_meter_start(hass: HomeAssistant) -> None:
    states = [
        _state("105", 1, "kWh"),
        _state("103", 10, "kWh"),
        _state("100.5", 19, "kWh"),
        _state("100", 120, "kWh"),
    ]
    with _patch(states):
        start = await history.async_meter_start(hass, "sensor.x", NOW - timedelta(hours=6), NOW)
    assert start.start_kwh == 100
    assert start.started_at == NOW - timedelta(minutes=19)


async def test_meter_start_none(hass: HomeAssistant) -> None:
    since = NOW - timedelta(hours=6)
    assert await history.async_meter_start(hass, None, since, NOW) is None
    with _patch([_state("100", 1, "kWh")]):
        assert await history.async_meter_start(hass, "sensor.x", since, NOW) is None
    with _patch([_state("100", 60, "kWh"), _state("90", 70, "kWh")]):
        assert await history.async_meter_start(hass, "sensor.x", since, NOW) is None
    with _patch([_state("100", 1, "kWh"), _state("100", 5, "kWh")]):
        assert await history.async_meter_start(hass, "sensor.x", since, NOW) is None
    with _patch([_state("100.01", 1, "kWh"), _state("100", 5, "kWh")]):
        assert await history.async_meter_start(hass, "sensor.x", since, NOW) is None


async def test_states_without_recorder(hass: HomeAssistant) -> None:
    assert await history._async_states(
        hass, "sensor.x", NOW, NOW, descending=True, attributes=False
    ) == []


async def test_states_recorder_error(hass: HomeAssistant) -> None:
    hass.config.components.add("recorder")
    with patch(
        "homeassistant.components.recorder.get_instance", side_effect=RuntimeError("weg")
    ):
        assert await history._async_states(
            hass, "sensor.x", NOW, NOW, descending=True, attributes=False
        ) == []


async def test_states_from_recorder(hass: HomeAssistant) -> None:
    hass.config.components.add("recorder")

    class _Instance:
        async def async_add_executor_job(self, func):
            return {"sensor.x": [_state("5", 1)]}

    with patch("homeassistant.components.recorder.get_instance", return_value=_Instance()):
        states = await history._async_states(
            hass, "sensor.x", NOW, NOW, descending=True, attributes=False
        )
    assert [s.state for s in states] == ["5"]


def _entity_state(entity: str, value: str, minutes_ago: float, unit: str | None = None) -> State:
    at = NOW - timedelta(minutes=minutes_ago)
    attrs = {"unit_of_measurement": unit} if unit else {}
    return State(entity, value, attrs, last_changed=at, last_updated=at, last_reported=at)


def _patch_by_entity(states: dict[str, list[State]]):
    async def _fake(hass, entity_id, *args, **kwargs):
        return states.get(entity_id, [])

    return patch.object(history, "_async_states", _fake)


async def test_charge_curve_merges_power_and_soc(hass: HomeAssistant) -> None:
    start = NOW - timedelta(minutes=30)
    states = {
        "sensor.power": [
            _entity_state("sensor.power", "0", 40, "W"),  # Stand zu Beginn (vor start)
            _entity_state("sensor.power", "11000", 29, "W"),
            _entity_state("sensor.power", "unavailable", 20, "W"),
            _entity_state("sensor.power", "6000", 10, "W"),
        ],
        "sensor.soc": [
            _entity_state("sensor.soc", "20", 35),
            _entity_state("sensor.soc", "30", 15),
        ],
    }
    with _patch_by_entity(states):
        curve = await history.async_charge_curve(hass, "sensor.power", "sensor.soc", start, NOW)
    assert curve[0]["t"] == start.isoformat()
    assert curve[0]["power_kw"] == 0 and curve[0]["soc"] == 20
    assert {"t": (NOW - timedelta(minutes=29)).isoformat(), "power_kw": 11.0, "soc": 20} in curve
    # Treppe: eine Sekunde vor dem Sprung auf 11 kW steht noch der alte Wert.
    assert {"t": (NOW - timedelta(minutes=29, seconds=1)).isoformat(), "power_kw": 0, "soc": 20} in curve
    assert curve[-1]["t"] == NOW.isoformat()
    assert curve[-1]["power_kw"] == 6.0 and curve[-1]["soc"] == 30


async def test_charge_curve_keeps_steps_and_limits_points(hass: HomeAssistant) -> None:
    start = NOW - timedelta(hours=8)
    power = [
        _entity_state("sensor.power", "11", 8 * 60 - i / 6, "kW") for i in range(0, 8 * 60 * 6)
    ]
    power[-1] = _entity_state("sensor.power", "4", 1, "kW")
    with _patch_by_entity({"sensor.power": power}):
        curve = await history.async_charge_curve(hass, "sensor.power", None, start, NOW)
    assert len(curve) <= history.MAX_CURVE_POINTS
    assert curve[0]["t"] == start.isoformat() and curve[-1]["t"] == NOW.isoformat()


async def test_charge_curve_without_data(hass: HomeAssistant) -> None:
    assert await history.async_charge_curve(hass, None, None, NOW - timedelta(hours=1), NOW) is None
    with _patch_by_entity({}):
        assert (
            await history.async_charge_curve(hass, "sensor.power", "sensor.soc", NOW - timedelta(hours=1), NOW)
            is None
        )
