"""Config flow for the SettleUp integration."""
from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SettleUpAPI, SettleUpAuthError
from .const import (
    CONF_API_KEY,
    CONF_EMAIL,
    CONF_REFRESH_TOKEN,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    OPT_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_KEY):  str,
        vol.Required(CONF_EMAIL):    str,
        vol.Required(CONF_PASSWORD): str,
    }
)

STEP_TOKEN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_KEY):       str,
        vol.Required(CONF_REFRESH_TOKEN): str,
    }
)


class SettleUpConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for SettleUp."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return SettleUpOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Offer a choice of sign-in method."""
        return self.async_show_menu(
            step_id      = "user",
            menu_options = ["credentials", "token"],
        )

    async def async_step_credentials(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle email and password sign-in."""
        errors: dict[str, str] = {}

        if user_input is not None:
            api, errors = await self._async_validate(user_input)
            if api is not None:
                await self.async_set_unique_id(api.user_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title = user_input[CONF_EMAIL],
                    data  = user_input,
                )

        return self.async_show_form(
            step_id     = "credentials",
            data_schema = STEP_USER_SCHEMA,
            errors      = errors,
        )

    async def async_step_token(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle refresh-token sign-in, for Google and Apple accounts."""
        errors: dict[str, str] = {}

        if user_input is not None:
            api, errors = await self._async_validate(user_input)
            if api is not None:
                await self.async_set_unique_id(api.user_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Settle Up", data=user_input)

        return self.async_show_form(
            step_id     = "token",
            data_schema = STEP_TOKEN_SCHEMA,
            errors      = errors,
        )

    async def _async_validate(
        self, user_input: dict[str, Any]
    ) -> tuple[SettleUpAPI | None, dict[str, str]]:
        """Validate either credential shape, returning the client and an errors dict."""
        token = user_input.get(CONF_REFRESH_TOKEN)
        api = SettleUpAPI(
            api_key       = user_input[CONF_API_KEY],
            session       = async_get_clientsession(self.hass),
            email         = user_input.get(CONF_EMAIL, ""),
            password      = user_input.get(CONF_PASSWORD, ""),
            refresh_token = token,
        )
        try:
            await api.ensure_token()
        except SettleUpAuthError as err:
            _LOGGER.warning("SettleUp token refresh failed: %s", err)
            return None, {"base": "invalid_token"}
        except RuntimeError as err:
            _LOGGER.warning("SettleUp login failed: %s", err)
            return None, {"base": "invalid_token" if token else "invalid_auth"}
        except aiohttp.ClientError:
            return None, {"base": "cannot_connect"}
        except Exception:
            _LOGGER.exception("Unexpected exception validating SettleUp credentials")
            return None, {"base": "unknown"}
        return api, {}

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Begin reauth, routing to the step matching how this entry authenticates."""
        if CONF_REFRESH_TOKEN in self._get_reauth_entry().data:
            return await self.async_step_reauth_token()
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_token(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show form to supply a fresh refresh token after the old one was revoked."""
        errors: dict[str, str] = {}

        if user_input is not None:
            api, errors = await self._async_validate(user_input)
            if api is not None:
                await self.async_set_unique_id(api.user_id)
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(), data=user_input
                )

        return self.async_show_form(
            step_id     = "reauth_token",
            data_schema = STEP_TOKEN_SCHEMA,
            errors      = errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow the user to update connection settings."""
        errors: dict[str, str] = {}
        reconfigure_entry = self._get_reconfigure_entry()
        schema = (
            STEP_TOKEN_SCHEMA
            if CONF_REFRESH_TOKEN in reconfigure_entry.data
            else STEP_USER_SCHEMA
        )

        if user_input is not None:
            api, errors = await self._async_validate(user_input)
            if api is not None:
                await self.async_set_unique_id(api.user_id)
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    reconfigure_entry, data=user_input
                )

        return self.async_show_form(
            step_id     = "reconfigure",
            data_schema = self.add_suggested_values_to_schema(
                schema, reconfigure_entry.data
            ),
            errors      = errors,
        )

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show form to update credentials after auth failure."""
        errors: dict[str, str] = {}

        if user_input is not None:
            api, errors = await self._async_validate(user_input)
            if api is not None:
                await self.async_set_unique_id(api.user_id)
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(), data=user_input
                )

        return self.async_show_form(
            step_id     = "reauth_confirm",
            data_schema = STEP_USER_SCHEMA,
            errors      = errors,
        )


class SettleUpOptionsFlow(OptionsFlow):
    """Options flow to configure the polling interval."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options form."""
        if user_input is not None:
            return self.async_create_entry(data={
                **self.config_entry.options,
                OPT_SCAN_INTERVAL: user_input[OPT_SCAN_INTERVAL],
            })

        current = self.config_entry.options.get(
            OPT_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL // 60
        )
        return self.async_show_form(
            step_id     = "init",
            data_schema = vol.Schema({
                vol.Required(OPT_SCAN_INTERVAL, default=current): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                ),
            }),
        )
