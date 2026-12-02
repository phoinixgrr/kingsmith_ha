"""Config flow for the Kingsmith WalkingPad."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig, SelectSelectorMode

from .const import CONF_WEIGHT, DEFAULT_WEIGHT, DOMAIN, MAX_WEIGHT, MIN_WEIGHT, SERVICE_UUID
from .proxy_guard import CONF_BLOCKED_PROXIES, proxy_choices

NAME_PREFIX = "KS-"


class WalkingPadConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for a WalkingPad."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Options: the body weight used for the calorie estimate, and proxies never to connect through."""
        return WalkingPadOptionsFlow()

    def __init__(self) -> None:
        self._discovery: BluetoothServiceInfoBleak | None = None
        self._found: dict[str, BluetoothServiceInfoBleak] = {}

    async def async_step_bluetooth(self, discovery_info: BluetoothServiceInfoBleak) -> ConfigFlowResult:
        """Handle a discovered walking pad."""
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._discovery = discovery_info
        self.context["title_placeholders"] = {"name": _title(discovery_info)}
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Confirm adding a discovered walking pad."""
        assert self._discovery is not None
        if user_input is not None:
            return self.async_create_entry(
                title=_title(self._discovery),
                data={CONF_ADDRESS: self._discovery.address},
            )
        self._set_confirm_only()
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={"name": _title(self._discovery)},
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Pick a walking pad from those currently seen."""
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=_title(self._found[address]), data={CONF_ADDRESS: address})

        current = self._async_current_ids()
        self._found = {
            info.address: info
            for info in async_discovered_service_info(self.hass, connectable=True)
            if info.address not in current
            and SERVICE_UUID in info.service_uuids
            and (info.name or "").startswith(NAME_PREFIX)
        }
        if not self._found:
            return self.async_abort(reason="no_devices_found")
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_ADDRESS): vol.In({a: f"{_title(i)} ({a})" for a, i in self._found.items()})}
            ),
        )


class WalkingPadOptionsFlow(OptionsFlow):
    """Ask for the body weight and the Bluetooth proxies never to connect through."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Store the body weight and the blocked proxies."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        current = self.config_entry.options.get(CONF_WEIGHT, DEFAULT_WEIGHT)
        blocked = list(self.config_entry.options.get(CONF_BLOCKED_PROXIES, []))
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_WEIGHT, default=current): vol.All(
                        vol.Coerce(float), vol.Range(min=MIN_WEIGHT, max=MAX_WEIGHT)
                    ),
                    vol.Optional(CONF_BLOCKED_PROXIES, default=blocked): SelectSelector(
                        SelectSelectorConfig(
                            options=proxy_choices(self.hass, blocked),
                            multiple=True,
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                }
            ),
        )


def _title(info: BluetoothServiceInfoBleak) -> str:
    return f"{info.name} {info.address[-5:].replace(':', '')}"
