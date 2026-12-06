"""Gemeinsame Fixtures: ein Lademonitor-Server als Attrappe (MockClient).

Die Tests laufen gegen den echten Home-Assistant-Kern aus
pytest-homeassistant-custom-component, nur die HTTP-Seite ist ersetzt."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lademonitor.const import (
    CONF_BASE_URL,
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USERNAME,
    DOMAIN,
)

pytest_plugins = "pytest_homeassistant_custom_component"

VEHICLE = {
    "id": "veh-1",
    "external_id": "enyaq",
    "name": "Enyaq",
    "brand": "Škoda",
    "model": "Enyaq 85",
    "license_plate": "S-XY 123",
}

STATS = {
    "total_cost": 123.45,
    "total_kwh": 456.7,
    "avg_price_per_kwh": 0.27,
    "avg_consumption_kwh_per_100km": 17.8,
    "price_per_100km": 4.8,
    "total_km_driven": 2500,
    "ac_share_pct": 80.0,
    "dc_share_pct": 20.0,
    "ac_kwh": 365.4,
    "dc_kwh": 91.3,
    "total_sessions": 12,
    "monthly": [
        {"month": "2026-11", "total_cost": 50.0, "total_kwh": 200.0, "session_count": 5,
         "avg_consumption_kwh_per_100km": 18.0},
    ],
    "by_provider": [
        {"provider_name": f"P{i}", "total_kwh": 10.0 * (7 - i), "total_cost": 3.0} for i in range(6)
    ]
    + [{"provider_name": "Ohne Anbieter", "total_kwh": 1.0, "total_cost": 0.5}],
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Ohne das laedt HA keine Integrationen aus custom_components."""


@pytest.fixture
def entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Lademonitor (domi)",
        unique_id="http://lademonitor.local::domi",
        data={
            CONF_BASE_URL: "http://lademonitor.local",
            CONF_USERNAME: "domi",
            CONF_PASSWORD: "geheim",
            CONF_TOKEN: "token-1",
        },
    )


@pytest.fixture
def client() -> Generator[AsyncMock]:
    """Ersetzt den API-Client in Integration und Einrichtungsdialog."""
    with (
        patch(
            "custom_components.lademonitor.LademonitorApiClient", autospec=True
        ) as client_cls,
        patch(
            "custom_components.lademonitor.config_flow.LademonitorApiClient",
            new=client_cls,
        ),
    ):
        mock = client_cls.return_value

        def _construct(*args: Any, token: str | None = None, **kwargs: Any) -> AsyncMock:
            # Wie der echte Client: startet mit dem gespeicherten Token.
            mock.token = token
            return mock

        client_cls.side_effect = _construct
        mock.async_login.return_value = "token-1"
        mock.async_get_vehicles.return_value = [dict(VEHICLE)]
        mock.async_get_stats_summary.return_value = dict(STATS)
        mock.async_push_charging_session.return_value = {"id": "s-1"}
        mock.async_report_active_session.return_value = None
        yield mock


async def setup_entry(hass: Any, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
