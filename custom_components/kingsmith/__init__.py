"""Kingsmith WalkingPad (Wi-linktech WLT6200) over Bluetooth LE."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant

from .const import CONF_WEIGHT, DEFAULT_WEIGHT
from .coordinator import WalkingPadDevice
from .proxy_guard import CONF_BLOCKED_PROXIES

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.NUMBER, Platform.SENSOR, Platform.SWITCH]

type WalkingPadConfigEntry = ConfigEntry[WalkingPadDevice]


async def async_setup_entry(hass: HomeAssistant, entry: WalkingPadConfigEntry) -> bool:
    """Set up a walking pad from a config entry."""
    device = WalkingPadDevice(hass, entry.data[CONF_ADDRESS], entry.title, entry.entry_id)
    device.weight_kg = entry.options.get(CONF_WEIGHT, DEFAULT_WEIGHT)
    device.blocked_proxies = frozenset(entry.options.get(CONF_BLOCKED_PROXIES, ()))
    entry.runtime_data = device
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await device.async_start()
    return True


async def _async_options_updated(hass: HomeAssistant, entry: WalkingPadConfigEntry) -> None:
    """Use a changed body weight for the calories that follow, and changed blocked proxies from the next
    connection attempt on, without dropping the link."""
    entry.runtime_data.weight_kg = entry.options.get(CONF_WEIGHT, DEFAULT_WEIGHT)
    entry.runtime_data.blocked_proxies = frozenset(entry.options.get(CONF_BLOCKED_PROXIES, ()))


async def async_unload_entry(hass: HomeAssistant, entry: WalkingPadConfigEntry) -> bool:
    """Unload a config entry."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_stop()
    return unloaded
