"""API-Client gegen nachgebaute HTTP-Antworten."""

from __future__ import annotations

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.lademonitor.api import (
    LademonitorApiClient,
    LademonitorApiError,
    LademonitorAuthError,
    LademonitorConnectionError,
    is_temporary,
)

URL = "http://srv"


def _client(hass: HomeAssistant, token: str | None = None) -> LademonitorApiClient:
    return LademonitorApiClient(async_get_clientsession(hass), URL + "/", "u", "p", token=token)


async def test_login_and_requests(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(f"{URL}/api/auth/login", json={"token": "t1"})
    aioclient_mock.get(f"{URL}/api/vehicles", json=[{"id": "v"}])
    aioclient_mock.get(f"{URL}/api/stats/summary", json={"total_kwh": 1})
    aioclient_mock.post(f"{URL}/api/sessions/auto", json={"id": "s"})
    aioclient_mock.post(f"{URL}/api/sessions/active", status=204)
    client = _client(hass)
    assert await client.async_get_vehicles() == [{"id": "v"}]
    assert client.token == "t1"
    assert await client.async_get_stats_summary("v") == {"total_kwh": 1}
    assert await client.async_push_charging_session({"a": 1}) == {"id": "s"}
    assert await client.async_report_active_session({"a": 1}) is None
    assert aioclient_mock.mock_calls[1][3] == {"Authorization": "Bearer t1"}


async def test_relogin_on_401(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(f"{URL}/api/auth/login", json={"token": "neu"})
    aioclient_mock.get(f"{URL}/api/vehicles", status=401)
    client = _client(hass, token="alt")
    with pytest.raises(LademonitorAuthError):
        await client.async_get_vehicles()
    assert client.token == "neu"
    # einmal mit altem, einmal mit neuem Token
    assert [call[0] for call in aioclient_mock.mock_calls].count("GET") == 2


async def test_login_rejected(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(f"{URL}/api/auth/login", status=401)
    with pytest.raises(LademonitorAuthError):
        await _client(hass).async_login()


async def test_login_connection_error(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(f"{URL}/api/auth/login", exc=aiohttp.ClientError("weg"))
    with pytest.raises(LademonitorConnectionError):
        await _client(hass).async_login()


async def test_request_connection_error(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{URL}/api/vehicles", exc=aiohttp.ClientError("weg"))
    with pytest.raises(LademonitorConnectionError):
        await _client(hass, token="t").async_get_vehicles()


@pytest.mark.parametrize(
    ("kwargs", "detail"),
    [
        ({"json": {"detail": "Fahrzeug nicht gefunden"}}, "Fahrzeug nicht gefunden"),
        ({"text": "kein json"}, ""),
    ],
)
async def test_error_detail(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, kwargs: dict, detail: str
) -> None:
    aioclient_mock.post(f"{URL}/api/sessions/auto", status=404, **kwargs)
    with pytest.raises(LademonitorApiError) as err:
        await _client(hass, token="t").async_push_charging_session({})
    assert err.value.status == 404
    assert detail in str(err.value)


def test_is_temporary() -> None:
    assert is_temporary(LademonitorAuthError())
    assert is_temporary(LademonitorConnectionError())
    assert is_temporary(LademonitorApiError("x", 503))
    assert is_temporary(LademonitorApiError("x", 429))
    assert is_temporary(LademonitorApiError("x"))
    assert not is_temporary(LademonitorApiError("x", 404))
    assert not is_temporary(ValueError())


async def test_login_timeout(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(f"{URL}/api/auth/login", exc=TimeoutError())
    with pytest.raises(LademonitorConnectionError, match="Zeitüberschreitung"):
        await _client(hass).async_login()


async def test_request_timeout(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """Ein Timeout ist voruebergehend, der Push muss in die Warteschlange."""
    aioclient_mock.get(f"{URL}/api/vehicles", exc=TimeoutError())
    with pytest.raises(LademonitorConnectionError):
        await _client(hass, token="t").async_get_vehicles()
