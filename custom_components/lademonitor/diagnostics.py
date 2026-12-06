"""Diagnose-Download (Einstellungen -> Geräte & Dienste -> Lademonitor ->
⋮ -> Diagnose herunterladen).

Zugangsdaten, Server-Adresse und alles Persönliche (Namen, Kennzeichen,
Personaldaten aus dem Erstattungsbericht, Positionen) werden entfernt, damit
die Datei in einem GitHub-Issue landen darf."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_BASE_URL, CONF_PASSWORD, CONF_TOKEN, CONF_USERNAME
from .coordinator import LademonitorConfigEntry

TO_REDACT = {
    CONF_BASE_URL,
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USERNAME,
    "title",
    "unique_id",
    "name",
    "external_id",
    "vehicle_external_id",
    "vin",
    "license_plate",
    "employee_name",
    "employee_number",
    "latitude",
    "longitude",
    "notes",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: LademonitorConfigEntry
) -> dict[str, Any]:
    runtime = entry.runtime_data
    coordinator = runtime.coordinator
    data = coordinator.data
    return async_redact_data(
        {
            "entry": {
                "title": entry.title,
                "unique_id": entry.unique_id,
                "data": dict(entry.data),
                "options": dict(entry.options),
            },
            "coordinator": {
                "last_update_success": coordinator.last_update_success,
                "update_interval": str(coordinator.update_interval),
            },
            "vehicles": list(data.vehicles.values()) if data else [],
            "stats": data.stats if data else {},
            "pending_sessions": [
                {"vehicle_external_id": vehicle, **pending}
                for vehicle, pending in runtime.session_store.items.items()
            ],
            "failed_pushes": runtime.failed_pushes.items,
        },
        TO_REDACT,
    )
