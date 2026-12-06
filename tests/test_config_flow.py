"""Einrichtungsdialog: Anmeldung, Fehler, Dubletten, Reauth, Neukonfiguration, Optionen."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lademonitor.api import LademonitorAuthError, LademonitorConnectionError
from custom_components.lademonitor.const import (
    CONF_BASE_URL,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL_MINUTES,
    CONF_TOKEN,
    CONF_USERNAME,
    DOMAIN,
)

from .conftest import setup_entry

USER_INPUT = {
    CONF_BASE_URL: " http://lademonitor.local/ ",
    CONF_USERNAME: "domi",
    CONF_PASSWORD: "geheim",
}


async def test_user_flow_creates_entry(hass: HomeAssistant, client: AsyncMock) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}

    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Lademonitor (domi)"
    assert result["data"] == {
        CONF_BASE_URL: "http://lademonitor.local",
        CONF_USERNAME: "domi",
        CONF_PASSWORD: "geheim",
        CONF_TOKEN: "token-1",
    }
    assert result["result"].unique_id == "http://lademonitor.local::domi"


@pytest.mark.parametrize(
    ("side_effect", "error"),
    [
        (LademonitorAuthError("nope"), "invalid_auth"),
        (LademonitorConnectionError("down"), "cannot_connect"),
        (ValueError("kaputt"), "unknown"),
    ],
)
async def test_user_flow_errors_recover(
    hass: HomeAssistant, client: AsyncMock, side_effect: Exception, error: str
) -> None:
    client.async_login.side_effect = side_effect
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    client.async_login.side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_already_configured(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry
) -> None:
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry) -> None:
    await setup_entry(hass, entry)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    client.async_login.side_effect = LademonitorAuthError("nope")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "falsch"}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    client.async_login.side_effect = None
    client.async_login.return_value = "token-2"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "neu"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "neu"
    assert entry.data[CONF_TOKEN] == "token-2"


async def test_reconfigure(hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry) -> None:
    await setup_entry(hass, entry)
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"

    client.async_login.side_effect = LademonitorConnectionError("down")
    new = {CONF_BASE_URL: "https://neu.example/", CONF_USERNAME: "domi", CONF_PASSWORD: "geheim"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], new)
    assert result["errors"] == {"base": "cannot_connect"}

    client.async_login.side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], new)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_BASE_URL] == "https://neu.example"
    assert entry.unique_id == "https://neu.example::domi"


async def test_reconfigure_to_other_existing_account(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry
) -> None:
    other = MockConfigEntry(domain=DOMAIN, unique_id="https://neu.example::domi", data={})
    other.add_to_hass(hass)
    await setup_entry(hass, entry)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_BASE_URL: "https://neu.example", CONF_USERNAME: "domi", CONF_PASSWORD: "x"},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow_reloads(
    hass: HomeAssistant, client: AsyncMock, entry: MockConfigEntry
) -> None:
    await setup_entry(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL_MINUTES: 30}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_SCAN_INTERVAL_MINUTES: 30}
    assert entry.runtime_data.coordinator.update_interval.total_seconds() == 1800
