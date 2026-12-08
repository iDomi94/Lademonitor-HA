"""Werte von VOR dem Einstecken aus dem Verlauf von Home Assistant (0.11.0).

Die Fahrzeug-Integrationen (MySkoda, Škoda Public API, VW ...) lesen den
Zustand aus der Hersteller-Cloud, meist alle 5-30 Minuten. Das Einstecken
fällt deshalb erst beim nächsten Abruf auf - bei DC-Laden kann der Akkustand
bis dahin schon um 20 Prozentpunkte gestiegen sein, und `soc_start` ist zu
hoch. Der Lademonitor-Server kann das zurückrechnen, wenn er den letzten
Akkustand VOR dem Erkennen kennt (dieselbe Rechnung wie beim MyŠkoda-Abruf im
Server, `charge_detection.backdate_pushed_start`). Der steht im Verlauf
(Recorder).

Mit Wallbox-Zähler geht es genauer: der erste Anstieg des Zählers ist der
gemessene Ladebeginn, der Stand davor der richtige Ausgangswert für die kWh.
Vorher fehlte der vor dem Erkennen geladene Anteil auch dort.

Alles hier ist "bestmöglich": ohne Recorder, ohne Verlauf oder bei einem
Fehler kommt None zurück und der Ladevorgang läuft wie bisher.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial

from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util

from .energy_meter import state_to_kwh

_LOGGER = logging.getLogger(__name__)

# So weit wird im Verlauf zurückgesehen. Älter hilft dem Server ohnehin nicht
# (er nimmt den Wert davor nur, wenn er höchstens eine Stunde alt ist).
LOOKBACK = timedelta(hours=6)

# Hat sich der Akkustand beim Erkennen geändert (also innerhalb dieses
# Fensters vor dem Aufruf), ist der Wert davor der vor dem Einstecken. Ändert
# er sich nicht, wurde nichts verschluckt.
DETECT_WINDOW = timedelta(minutes=5)

# Zählerstände, die weiter als das auseinanderliegen, gehören nicht zu einem
# durchgehenden Ladevorgang - davor lag der Zähler still.
MAX_METER_STEP = timedelta(minutes=20)

# Ab so viel Anstieg gilt der Zähler als "lädt" (Standby der Wallbox zählt
# nicht).
MIN_METER_RISE_KWH = 0.05


@dataclass
class MeterStart:
    """Gemessener Ladebeginn laut Wallbox-Zähler."""

    start_kwh: float
    started_at: datetime


def _soc(state: State) -> int | None:
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    return int(round(value)) if 0 <= value <= 100 else None


def _seen_at(state: State) -> datetime:
    """Wann der Wert zuletzt gemeldet wurde - auch ohne Änderung
    (`last_reported`, HA 2024.3+), sonst wann er sich zuletzt geändert hat."""
    return getattr(state, "last_reported", None) or state.last_updated


async def _async_states(
    hass: HomeAssistant,
    entity_id: str,
    start: datetime,
    end: datetime,
    *,
    descending: bool,
    attributes: bool,
) -> list[State]:
    if "recorder" not in hass.config.components:
        return []
    try:
        from homeassistant.components.recorder import get_instance, history

        result = await get_instance(hass).async_add_executor_job(
            partial(
                history.state_changes_during_period,
                hass,
                start,
                end,
                entity_id,
                no_attributes=not attributes,
                descending=descending,
                include_start_time_state=True,
            )
        )
    except Exception:  # noqa: BLE001 - nie den Ladebeginn scheitern lassen
        _LOGGER.debug("Verlauf von %s nicht lesbar", entity_id, exc_info=True)
        return []
    return list(result.get(entity_id) or [])


async def async_soc_before(
    hass: HomeAssistant, entity_id: str | None, now: datetime
) -> tuple[int, datetime] | None:
    """Letzter Akkustand VOR dem Erkennen samt Zeitpunkt, oder None, wenn
    nichts verschluckt wurde oder der Verlauf ihn nicht hergibt."""
    if not entity_id:
        return None
    states = await _async_states(
        hass, entity_id, now - LOOKBACK, now, descending=True, attributes=False
    )
    if not states or _soc(states[0]) is None:
        return None
    if now - states[0].last_changed > DETECT_WINDOW:
        return None
    for state in states[1:]:
        value = _soc(state)
        if value is not None:
            return value, _seen_at(state)
    return None


async def async_meter_start(
    hass: HomeAssistant, entity_id: str | None, since: datetime, now: datetime
) -> MeterStart | None:
    """Erster Anstieg des Wallbox-Zählers vor dem Erkennen, oder None.

    Vom jetzigen Stand rückwärts, solange der Zähler in kurzen Abständen
    gestiegen ist; der Stand davor ist der Ausgangswert. Ein Zähler, der beim
    Erkennen noch stillsteht (Ladung per Timer, noch nicht begonnen), ergibt
    None - dann gilt wie bisher der Stand beim Erkennen."""
    if not entity_id:
        return None
    states = await _async_states(
        hass, entity_id, max(since, now - LOOKBACK), now, descending=True, attributes=True
    )
    values = [
        (kwh, state.last_changed)
        for state in states
        if (kwh := state_to_kwh(state)) is not None
    ]
    if len(values) < 2 or now - values[0][1] > MAX_METER_STEP:
        return None  # zuletzt nicht mehr gestiegen - beim Erkennen lief nichts
    first_rise = None
    for (newer_kwh, newer_at), (older_kwh, older_at) in zip(values, values[1:]):
        if older_kwh >= newer_kwh:
            break  # Stillstand oder Zurücksetzen - davor kein Laden
        first_rise = (older_kwh, newer_at)
        if newer_at - older_at > MAX_METER_STEP:
            break  # der ältere Stand lag still, hier begann der Anstieg
    if first_rise is None:
        return None
    start_kwh, started_at = first_rise
    if values[0][0] - start_kwh < MIN_METER_RISE_KWH or started_at >= now:
        return None
    return MeterStart(start_kwh=start_kwh, started_at=started_at)


# --------------------------------------------------------------------------
# Ladekurve (0.13.0): Leistung und Akkustand zwischen Ladebeginn und -ende
# --------------------------------------------------------------------------

# So viele Punkte gehen höchstens an den Server (der nimmt bis zu 720). Bei
# einem Wallbox-Sensor, der alle paar Sekunden meldet, wird auf gleich lange
# Zeitfenster gemittelt - etwa 30 KB je Ladevorgang.
MAX_CURVE_POINTS = 600

_POWER_FACTORS = {"w": 0.001, "kw": 1.0, "mw": 1000.0}
# Mehr leistet keine heutige Ladesäule; darüber ist es ein Einheitenfehler.
MAX_POWER_KW = 500.0


def _power_kw(state: State) -> float | None:
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    unit = str(state.attributes.get("unit_of_measurement") or "").strip().lower()
    factor = _POWER_FACTORS.get(unit, 1.0 if not unit else None)
    if factor is None:
        return None
    kw = value * factor
    return round(kw, 2) if 0 <= kw <= MAX_POWER_KW else None


def _downsample(points: list[dict], limit: int = MAX_CURVE_POINTS) -> list[dict]:
    """Mittelt auf höchstens `limit` gleich lange Zeitfenster; erster und
    letzter Punkt bleiben."""
    if len(points) <= limit:
        return points
    start = points[0]["_t"]
    span = max(1.0, points[-1]["_t"] - start)
    width = span / (limit - 2)
    buckets: dict[int, list[dict]] = {}
    for point in points[1:-1]:
        buckets.setdefault(int((point["_t"] - start) / width), []).append(point)
    result = [points[0]]
    for key in sorted(buckets):
        group = buckets[key]
        kws = [p["power_kw"] for p in group if p["power_kw"] is not None]
        socs = [p["soc"] for p in group if p["soc"] is not None]
        result.append(
            {
                "_t": sum(p["_t"] for p in group) / len(group),
                "power_kw": round(sum(kws) / len(kws), 2) if kws else None,
                "soc": round(sum(socs) / len(socs), 1) if socs else None,
            }
        )
    result.append(points[-1])
    return result


async def async_charge_curve(
    hass: HomeAssistant,
    power_entity: str | None,
    soc_entity: str | None,
    start: datetime,
    end: datetime,
) -> list[dict] | None:
    """Ladekurve aus dem Verlauf: ein Punkt je Änderung eines der beiden
    Sensoren, der jeweils andere mit seinem letzten Wert.

    Der Verlauf speichert nur Änderungen. Damit eine konstante Leistung (AC,
    11 kW über Stunden) nicht als schräge Linie zum nächsten Wert erscheint,
    bekommt jede Leistungsänderung einen Punkt eine Sekunde davor mit dem alten
    Wert - die Kurve bleibt eine Treppe. Ohne Leistungssensor ist es nur der
    Akkustand (für den Server trotzdem nützlich: Dauer je Prozentpunkt).

    Bestmöglich wie der Rest dieses Moduls: ohne Recorder oder bei einem
    Fehler None, und der Push läuft ohne Kurve.
    """
    if not power_entity and not soc_entity:
        return None
    events: list[tuple[datetime, str, float | None]] = []
    if power_entity:
        for state in await _async_states(
            hass, power_entity, start, end, descending=False, attributes=True
        ):
            events.append((max(state.last_changed, start), "kw", _power_kw(state)))
    if soc_entity:
        for state in await _async_states(
            hass, soc_entity, start, end, descending=False, attributes=False
        ):
            value = _soc(state)
            events.append((max(state.last_changed, start), "soc", value))
    if not events:
        return None
    events.sort(key=lambda e: e[0])

    points: list[dict] = []
    current = {"kw": None, "soc": None}
    for at, kind, value in events:
        if kind == "kw" and current["kw"] is not None and value != current["kw"] and points:
            before = at - timedelta(seconds=1)
            if before.timestamp() > points[-1]["_t"]:
                points.append(
                    {"_t": before.timestamp(), "power_kw": current["kw"], "soc": current["soc"]}
                )
        current[kind] = value
        point = {"_t": at.timestamp(), "power_kw": current["kw"], "soc": current["soc"]}
        if points and points[-1]["_t"] == point["_t"]:
            points[-1] = point
        else:
            points.append(point)
    # Endpunkt mit den letzten Werten, damit die Kurve bis zum Ladeende reicht.
    if points and end.timestamp() > points[-1]["_t"]:
        points.append({"_t": end.timestamp(), "power_kw": current["kw"], "soc": current["soc"]})
    points = [p for p in points if p["power_kw"] is not None or p["soc"] is not None]
    if len(points) < 2:
        return None
    return [
        {
            "t": dt_util.utc_from_timestamp(p["_t"]).isoformat(),
            "power_kw": p["power_kw"],
            "soc": p["soc"],
        }
        for p in _downsample(points)
    ]
