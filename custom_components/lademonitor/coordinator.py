"""DataUpdateCoordinator für Lademonitor.

Holt bei jedem Abruf die Fahrzeugliste (GET /api/vehicles) und je Fahrzeug
GET /api/stats/summary (siehe backend/app/routers/stats.py im Server-Repo).
Die Fahrzeugliste gehört mit dazu, damit ein im Server neu angelegtes
Fahrzeug ohne Neuladen als Gerät erscheint und ein gelöschtes verschwindet
(sensor.py)."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import LademonitorApiClient, LademonitorAuthError, LademonitorConnectionError
from .const import DOMAIN
from .session_store import FailedPushQueue, SessionStore

_LOGGER = logging.getLogger(__name__)


@dataclass
class LademonitorData:
    """Stand eines Abrufs: Fahrzeuge (nach Server-ID) und ihre Statistik."""

    vehicles: dict[str, dict[str, Any]] = field(default_factory=dict)
    stats: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass
class LademonitorRuntimeData:
    """Alles, was zu einem eingerichteten Konto gehört (entry.runtime_data)."""

    client: LademonitorApiClient
    coordinator: LademonitorCoordinator
    session_store: SessionStore
    failed_pushes: FailedPushQueue
    retry_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def vehicle_by_external_id(self, external_id: str) -> dict[str, Any] | None:
        data = self.coordinator.data
        if data is None:
            return None
        return next(
            (v for v in data.vehicles.values() if v.get("external_id") == external_id),
            None,
        )


type LademonitorConfigEntry = ConfigEntry[LademonitorRuntimeData]


class LademonitorCoordinator(DataUpdateCoordinator[LademonitorData]):
    """Pollt Fahrzeugliste und Statistik aller Fahrzeuge eines Kontos."""

    config_entry: LademonitorConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: LademonitorConfigEntry,
        client: LademonitorApiClient,
        update_interval: timedelta,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=update_interval,
        )
        self.client = client

    async def _async_update_data(self) -> LademonitorData:
        try:
            vehicles = await self.client.async_get_vehicles()
            data = LademonitorData(vehicles={vehicle["id"]: vehicle for vehicle in vehicles})
            for vehicle_id in data.vehicles:
                data.stats[vehicle_id] = await self.client.async_get_stats_summary(vehicle_id)
        except LademonitorAuthError as err:
            # api.py hat bereits einen automatischen Re-Login versucht - das
            # schlägt nur fehl, wenn sich auch das gespeicherte Passwort nicht
            # mehr einloggen lässt. Löst den HA-Reauth-Flow aus (siehe
            # config_flow.py::async_step_reauth).
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key="auth_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        except LademonitorConnectionError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        return data
