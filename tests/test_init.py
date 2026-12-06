"""Einrichten, Entladen, Fehler beim Start, Neuladen nur bei geändertem Intervall."""

from __future__ import annotations

from unittest.mock import AsyncMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lademonitor.api import LademonitorAuthError, LademonitorConnectionError
from custom_components.lademonitor.const import CONF_TOKEN, DOMAIN

from .conftest import setup_entry


async def test_setup_and_unload(hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry) -> None:
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.services.has_service(DOMAIN, "end_charging_session")

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    # Aktionen bleiben registriert (action-setup) und melden "nicht geladen".
    assert hass.services.has_service(DOMAIN, "end_charging_session")


async def test_setup_not_ready(hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry) -> None:
    client.async_get_vehicles.side_effect = LademonitorConnectionError("down")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_auth_failed_starts_reauth(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry
) -> None:
    client.async_get_vehicles.side_effect = LademonitorAuthError("nope")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


async def test_new_token_is_stored(hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry) -> None:
    async def _relogin() -> list:
        client.token = "token-neu"
        return [{"id": "veh-1", "external_id": "enyaq", "name": "Enyaq"}]

    client.async_get_vehicles.side_effect = _relogin
    await setup_entry(hass, entry)
    assert entry.data[CONF_TOKEN] == "token-neu"
    # Ein neues Token allein loest kein Neuladen aus.
    assert entry.state is ConfigEntryState.LOADED
