"""Config flow: SMA ID login, plant selection, re-authentication."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers import selector

from .api import SunnyPortalAuthError, SunnyPortalClient, SunnyPortalError
from .const import CONF_PLANT_ID, CONF_PLANT_NAME, DOMAIN

LOGIN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.EMAIL, autocomplete="username")
        ),
        vol.Required(CONF_PASSWORD): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD, autocomplete="current-password")
        ),
    }
)


async def _plants(username: str, password: str) -> list[dict[str, str]]:
    client = SunnyPortalClient(username, password)
    try:
        await client.login()
        return await client.get_plants()
    finally:
        await client.close()


class SunnyPortalConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._creds: dict[str, str] = {}
        self._plants: list[dict[str, str]] = []

    async def _check(self, user_input: dict[str, Any]) -> tuple[dict[str, str], list[dict[str, str]]]:
        try:
            return {}, await _plants(user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
        except SunnyPortalAuthError:
            return {"base": "invalid_auth"}, []
        except (SunnyPortalError, OSError):
            return {"base": "cannot_connect"}, []

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors, plants = await self._check(user_input)
            if not errors and not plants:
                errors = {"base": "no_plants"}
            if not errors:
                self._creds, self._plants = user_input, plants
                if len(plants) == 1:
                    return await self._create(plants[0])
                return await self.async_step_plant()
        return self.async_show_form(step_id="user", data_schema=LOGIN_SCHEMA, errors=errors)

    async def async_step_plant(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            plant = next(p for p in self._plants if p["id"] == user_input[CONF_PLANT_ID])
            return await self._create(plant)
        options = [selector.SelectOptionDict(value=p["id"], label=f"{p['name']} ({p['id']})") for p in self._plants]
        return self.async_show_form(
            step_id="plant",
            data_schema=vol.Schema(
                {vol.Required(CONF_PLANT_ID): selector.SelectSelector(selector.SelectSelectorConfig(options=options))}
            ),
        )

    async def _create(self, plant: dict[str, str]) -> ConfigFlowResult:
        await self.async_set_unique_id(plant["id"])
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=plant["name"],
            data={**self._creds, CONF_PLANT_ID: plant["id"], CONF_PLANT_NAME: plant["name"]},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            errors, _ = await self._check(user_input)
            if not errors:
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
        schema = self.add_suggested_values_to_schema(LOGIN_SCHEMA, {CONF_USERNAME: entry.data.get(CONF_USERNAME)})
        return self.async_show_form(step_id="reauth_confirm", data_schema=schema, errors=errors)
