"""Tests for the binary sensors."""

from __future__ import annotations

from unittest.mock import MagicMock

from custom_components.kingsmith.binary_sensor import ConnectionSensor, RunningSensor, async_setup_entry
from custom_components.kingsmith.coordinator import WalkingPadDevice

from .conftest import ADDRESS, IDLE_FRAME, RUNNING_FRAME, STARTING_FRAME


def make_device(hass) -> WalkingPadDevice:
    return WalkingPadDevice(hass, ADDRESS, "KS-HC-BR2C 5748")


async def test_setup_adds_both_sensors(hass):
    entry = MagicMock()
    entry.runtime_data = make_device(hass)
    added = []
    await async_setup_entry(hass, entry, lambda entities: added.extend(entities))
    assert sorted(e.unique_id for e in added) == [f"{ADDRESS}_connection", f"{ADDRESS}_running"]


def test_running_sensor_follows_the_belt(hass):
    device = make_device(hass)
    sensor = RunningSensor(device)
    assert sensor.is_on is None and not sensor.available
    device.connected = True
    device._async_notification(None, bytearray(RUNNING_FRAME))
    assert sensor.is_on is True and sensor.available
    device._async_notification(None, bytearray(STARTING_FRAME))
    assert sensor.is_on is False
    device._async_notification(None, bytearray(IDLE_FRAME))
    assert sensor.is_on is False
    device.connected = False
    assert not sensor.available


async def test_connection_sensor_follows_the_link(hass):
    device = make_device(hass)
    sensor = ConnectionSensor(device)
    sensor.async_write_ha_state = MagicMock()
    sensor.async_on_remove = MagicMock()
    await sensor.async_added_to_hass()
    assert sensor.is_on is False
    device.connected = True
    device._notify_listeners()
    assert sensor.is_on is True
    sensor.async_write_ha_state.assert_called()
