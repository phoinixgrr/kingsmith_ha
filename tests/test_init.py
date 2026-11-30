"""Tests for entry setup and unload."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.const import CONF_ADDRESS

import custom_components.kingsmith as integration

from .conftest import ADDRESS


async def test_setup_entry_starts_the_device(hass):
    entry = MagicMock(data={CONF_ADDRESS: ADDRESS}, title="KS-HC-BR2C 5748", entry_id="entry1")
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    with patch.object(integration, "WalkingPadDevice") as device_cls:
        device_cls.return_value.async_start = AsyncMock()
        assert await integration.async_setup_entry(hass, entry) is True
    device_cls.assert_called_once_with(hass, ADDRESS, "KS-HC-BR2C 5748", "entry1")
    hass.config_entries.async_forward_entry_setups.assert_awaited_once()
    device_cls.return_value.async_start.assert_awaited_once()


async def test_unload_entry_stops_the_device(hass):
    entry = MagicMock()
    entry.runtime_data.async_stop = AsyncMock()
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)
    assert await integration.async_unload_entry(hass, entry) is True
    entry.runtime_data.async_stop.assert_awaited_once()


async def test_failed_platform_unload_keeps_the_device_running(hass):
    entry = MagicMock()
    entry.runtime_data.async_stop = AsyncMock()
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=False)
    assert await integration.async_unload_entry(hass, entry) is False
    entry.runtime_data.async_stop.assert_not_awaited()


async def test_setup_uses_the_configured_weight_and_follows_changes(hass):
    entry = MagicMock(data={CONF_ADDRESS: ADDRESS}, title="KS-HC-BR2C 5748", options={"weight": 82.5})
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    with patch.object(integration, "WalkingPadDevice") as device_cls:
        device_cls.return_value.async_start = AsyncMock()
        await integration.async_setup_entry(hass, entry)
    assert device_cls.return_value.weight_kg == 82.5
    entry.add_update_listener.assert_called_once_with(integration._async_options_updated)

    entry.options = {"weight": 95.0}
    await integration._async_options_updated(hass, entry)
    assert entry.runtime_data.weight_kg == 95.0


async def test_setup_defaults_the_weight(hass):
    entry = MagicMock(data={CONF_ADDRESS: ADDRESS}, title="x", options={})
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    with patch.object(integration, "WalkingPadDevice") as device_cls:
        device_cls.return_value.async_start = AsyncMock()
        await integration.async_setup_entry(hass, entry)
    assert device_cls.return_value.weight_kg == 70.0
