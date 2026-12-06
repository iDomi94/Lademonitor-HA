"""Lademonitor Integration - Setup/Unload des ConfigEntry.

Die Aktionen (Push der Ladevorgaenge) liegen in services.py, die Abfrage der
Statistik in coordinator.py."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType

from .api import LademonitorApiClient
from .const import (
    CONF_BASE_URL,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL_MINUTES,
    CONF_TOKEN,
    CONF_USERNAME,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    RETRY_INTERVAL_MINUTES,
)
from .coordinator import LademonitorConfigEntry, LademonitorCoordinator, LademonitorRuntimeData
from .services import async_retry_failed, async_setup_services
from .session_store import FailedPushQueue, SessionStore

PLATFORMS = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: LademonitorConfigEntry) -> bool:
    client = LademonitorApiClient(
        async_get_clientsession(hass),
        entry.data[CONF_BASE_URL],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        token=entry.data.get(CONF_TOKEN),
    )
    scan_minutes = entry.options.get(
        CONF_SCAN_INTERVAL_MINUTES, int(DEFAULT_SCAN_INTERVAL.total_seconds() // 60)
    )
    coordinator = LademonitorCoordinator(hass, entry, client, timedelta(minutes=scan_minutes))
    # Erster Abruf prueft gleich Erreichbarkeit und Anmeldung: nicht
    # erreichbar -> ConfigEntryNotReady (HA versucht es spaeter erneut),
    # Anmeldung abgelehnt -> Reauth-Dialog.
    await coordinator.async_config_entry_first_refresh()

    # Der Abruf kann intern einen Re-Login ausgeloest haben (neues Token) -
    # speichern, damit der naechste Neustart nicht erneut anmelden muss.
    if client.token != entry.data.get(CONF_TOKEN):
        hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_TOKEN: client.token})

    session_store = SessionStore(hass, entry.entry_id)
    await session_store.async_load()
    failed_pushes = FailedPushQueue(hass, entry.entry_id)
    await failed_pushes.async_load()

    entry.runtime_data = LademonitorRuntimeData(
        client=client,
        coordinator=coordinator,
        session_store=session_store,
        failed_pushes=failed_pushes,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    async def _retry(_now: object) -> None:
        await async_retry_failed(hass, entry)

    entry.async_on_unload(
        async_track_time_interval(hass, _retry, timedelta(minutes=RETRY_INTERVAL_MINUTES))
    )
    if failed_pushes.items:
        # z.B. nach einem HA-Neustart waehrend des Serverausfalls
        entry.async_create_background_task(
            hass, async_retry_failed(hass, entry), "lademonitor_retry"
        )
    return True


async def _async_update_listener(hass: HomeAssistant, entry: LademonitorConfigEntry) -> None:
    """Neu laden, wenn sich das Abrufintervall geaendert hat. Aenderungen an
    den Zugangsdaten (Reauth, Neukonfiguration) laden der Einrichtungsdialog
    selbst neu, ein neues Token braucht gar keinen Neustart."""
    scan_minutes = entry.options.get(
        CONF_SCAN_INTERVAL_MINUTES, int(DEFAULT_SCAN_INTERVAL.total_seconds() // 60)
    )
    if entry.runtime_data.coordinator.update_interval != timedelta(minutes=scan_minutes):
        await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: LademonitorConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
