"""Diagnose: nichts Persönliches in der Datei."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lademonitor.diagnostics import async_get_config_entry_diagnostics

from .conftest import setup_entry


async def test_diagnostics_redacts(hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry) -> None:
    await setup_entry(hass, entry)
    await entry.runtime_data.session_store.async_begin("enyaq", 20, "AC")
    result = await async_get_config_entry_diagnostics(hass, entry)
    dumped = json.dumps(result, default=str)
    for secret in ("geheim", "token-1", "lademonitor.local", "domi", "S-XY 123", "enyaq"):
        assert secret not in dumped
    assert result["vehicles"][0]["model"] == "Enyaq 85"
    assert result["stats"]["veh-1"]["total_kwh"] == 456.7
    assert result["pending_sessions"][0]["soc_start"] == 20
    assert result["failed_pushes"] == []
