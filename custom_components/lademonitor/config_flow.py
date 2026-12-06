"""Config Flow für Lademonitor - fragt einmalig Server-URL + Zugangsdaten ab
und validiert per echtem Login-Call. Ersetzt das bisherige manuelle
'POST /api/auth/login per curl, Token in YAML eintragen' aus der
Home-Assistant-Anbindung des Server-Repos."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import LademonitorApiClient, LademonitorAuthError, LademonitorConnectionError
from .const import (
    CONF_BASE_URL,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL_MINUTES,
    CONF_TOKEN,
    CONF_USERNAME,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .coordinator import LademonitorConfigEntry

_LOGGER = logging.getLogger(__name__)

_URL = TextSelector(TextSelectorConfig(type=TextSelectorType.URL))
_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

# hassfest erlaubt keine URLs in den Uebersetzungen - die Beispiele kommen
# deshalb als Platzhalter.
_URL_EXAMPLES = {
    "example_url": "http://192.168.1.10:8111",
    "cloud_url": "https://lademonitor.cloud",
}


def _account_schema(defaults: Mapping[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_BASE_URL, default=defaults.get(CONF_BASE_URL, vol.UNDEFINED)): _URL,
            vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, vol.UNDEFINED)): str,
            vol.Required(CONF_PASSWORD): _PASSWORD,
        }
    )


async def _validate_login(hass: HomeAssistant, base_url: str, username: str, password: str) -> str:
    """Loggt sich testweise ein, gibt bei Erfolg das Token zurück. Wirft
    LademonitorAuthError/LademonitorConnectionError bei Fehlschlag."""
    client = LademonitorApiClient(async_get_clientsession(hass), base_url, username, password)
    return await client.async_login()


async def _try_login(
    hass: HomeAssistant, base_url: str, username: str, password: str, errors: dict[str, str]
) -> str | None:
    try:
        return await _validate_login(hass, base_url, username, password)
    except LademonitorAuthError:
        errors["base"] = "invalid_auth"
    except LademonitorConnectionError:
        errors["base"] = "cannot_connect"
    except Exception:  # noqa: BLE001 - z.B. ungueltige URL, kein JSON
        _LOGGER.exception("Unerwarteter Fehler beim Anmelden")
        errors["base"] = "unknown"
    return None


def _unique_id(base_url: str, username: str) -> str:
    return f"{base_url}::{username}"


class LademonitorConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            base_url = user_input[CONF_BASE_URL].strip().rstrip("/")
            username = user_input[CONF_USERNAME].strip()
            await self.async_set_unique_id(_unique_id(base_url, username))
            self._abort_if_unique_id_configured()
            token = await _try_login(self.hass, base_url, username, user_input[CONF_PASSWORD], errors)
            if token is not None:
                return self.async_create_entry(
                    title=f"Lademonitor ({username})",
                    data={
                        CONF_BASE_URL: base_url,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        CONF_TOKEN: token,
                    },
                )
        return self.async_show_form(
            step_id="user",
            data_schema=_account_schema(user_input),
            description_placeholders=_URL_EXAMPLES,
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            token = await _try_login(
                self.hass,
                entry.data[CONF_BASE_URL],
                entry.data[CONF_USERNAME],
                user_input[CONF_PASSWORD],
                errors,
            )
            if token is not None:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD], CONF_TOKEN: token},
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): _PASSWORD}),
            description_placeholders={"username": entry.data[CONF_USERNAME]},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Server-URL oder Konto ändern, ohne die Integration zu löschen -
        z.B. nach einem Umzug des Servers auf eine neue Adresse."""
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            base_url = user_input[CONF_BASE_URL].strip().rstrip("/")
            username = user_input[CONF_USERNAME].strip()
            unique_id = _unique_id(base_url, username)
            if unique_id != entry.unique_id and any(
                other.unique_id == unique_id
                for other in self._async_current_entries(include_ignore=False)
            ):
                return self.async_abort(reason="already_configured")
            token = await _try_login(self.hass, base_url, username, user_input[CONF_PASSWORD], errors)
            if token is not None:
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=unique_id,
                    title=f"Lademonitor ({username})",
                    data_updates={
                        CONF_BASE_URL: base_url,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        CONF_TOKEN: token,
                    },
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_account_schema(user_input or entry.data),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: LademonitorConfigEntry) -> LademonitorOptionsFlow:
        return LademonitorOptionsFlow()


class LademonitorOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_SCAN_INTERVAL_MINUTES: int(user_input[CONF_SCAN_INTERVAL_MINUTES])}
            )
        current = self.config_entry.options.get(
            CONF_SCAN_INTERVAL_MINUTES, int(DEFAULT_SCAN_INTERVAL.total_seconds() // 60)
        )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SCAN_INTERVAL_MINUTES, default=current): NumberSelector(
                        NumberSelectorConfig(
                            min=1, max=1440, step=1, mode=NumberSelectorMode.BOX,
                            unit_of_measurement="min",
                        )
                    )
                }
            ),
        )
