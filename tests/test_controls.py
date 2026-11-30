"""Tests for the button, switch and number."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from custom_components.kingsmith import button, number, switch
from custom_components.kingsmith.coordinator import WalkingPadDevice

from .conftest import ADDRESS, IDLE_FRAME, RUNNING_FRAME, STANDBY_FRAME, STARTING_FRAME


def make_device(hass) -> WalkingPadDevice:
    device = WalkingPadDevice(hass, ADDRESS, "KS-HC-BR2C 5748")
    device.async_wake = AsyncMock()
    device.async_start_belt = AsyncMock()
    device.async_stop_belt = AsyncMock()
    device.async_set_speed = AsyncMock()
    return device


async def test_platforms_add_one_control_each(hass):
    entry = MagicMock()
    entry.runtime_data = make_device(hass)
    for module, name, unique in ((button, "WakeButton", "wake"), (switch, "BeltSwitch", "belt"), (number, "SpeedNumber", "set_speed")):
        added: list = []
        await module.async_setup_entry(hass, entry, lambda entities, added=added: added.extend(entities))
        assert len(added) == 1 and type(added[0]).__name__ == name
        assert added[0].unique_id == f"{ADDRESS}_{unique}"


def test_controls_are_unavailable_until_the_pad_answers(hass):
    device = make_device(hass)
    controls = [button.WakeButton(device), switch.BeltSwitch(device), number.SpeedNumber(device)]
    assert not any(c.available for c in controls)
    device.connected = True
    device._async_notification(None, bytearray(STANDBY_FRAME))
    assert all(c.available for c in controls)
    device.connected = False
    assert not any(c.available for c in controls)


async def test_wake_button_wakes(hass):
    device = make_device(hass)
    await button.WakeButton(device).async_press()
    device.async_wake.assert_awaited_once()


async def test_switch_state_and_actions(hass):
    device = make_device(hass)
    belt = switch.BeltSwitch(device)
    assert belt.is_on is None
    for frame, expected in ((STANDBY_FRAME, False), (IDLE_FRAME, False), (STARTING_FRAME, True), (RUNNING_FRAME, True)):
        device._async_notification(None, bytearray(frame))
        assert belt.is_on is expected
    await belt.async_turn_on()
    device.async_start_belt.assert_awaited_once()
    await belt.async_turn_off()
    device.async_stop_belt.assert_awaited_once()


async def test_number_shows_the_speed_only_while_running_and_sets_it(hass):
    device = make_device(hass)
    speed = number.SpeedNumber(device)
    assert speed.native_value is None
    device._async_notification(None, bytearray(IDLE_FRAME))
    assert speed.native_value is None
    device._async_notification(None, bytearray(RUNNING_FRAME))
    assert speed.native_value == 3.6
    assert (speed.native_min_value, speed.native_max_value, speed.native_step) == (1.0, 12.0, 0.1)
    await speed.async_set_native_value(2.5)
    device.async_set_speed.assert_awaited_once_with(2.5)


async def test_controls_follow_device_updates(hass):
    device = make_device(hass)
    belt = switch.BeltSwitch(device)
    belt.async_write_ha_state = MagicMock()
    belt.async_on_remove = MagicMock()
    await belt.async_added_to_hass()
    device._async_notification(None, bytearray(RUNNING_FRAME))
    belt.async_write_ha_state.assert_called()
