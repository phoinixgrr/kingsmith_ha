"""Tests for the sensor entities."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

from custom_components.kingsmith.coordinator import WalkingPadDevice
from custom_components.kingsmith.sensor import (
    BELT_STATES,
    BeltStateSensor,
    CaloriesSensor,
    DistanceSensor,
    SessionTimeSensor,
    SpeedSensor,
    StepsSensor,
    async_setup_entry,
)

from .conftest import ADDRESS, IDLE_FRAME, RUNNING_FRAME, STANDBY_FRAME, STARTING_FRAME, WALKING_FRAME, status_frame


def make_device(hass) -> WalkingPadDevice:
    return WalkingPadDevice(hass, ADDRESS, "KS-HC-BR2C 5748")


def test_unavailable_until_the_pad_answers(hass):
    device = make_device(hass)
    sensors = [
        SpeedSensor(device),
        BeltStateSensor(device),
        SessionTimeSensor(device),
        StepsSensor(device),
        DistanceSensor(device),
        CaloriesSensor(device),
    ]
    assert not any(s.available for s in sensors)
    device.connected = True
    assert not any(s.available for s in sensors)  # linked, no status yet
    device._async_notification(None, bytearray(RUNNING_FRAME))
    assert all(s.available for s in sensors)
    device.connected = False
    assert not any(s.available for s in sensors)


def test_speed_sensor(hass):
    device = make_device(hass)
    sensor = SpeedSensor(device)
    assert sensor.native_value is None
    device._async_notification(None, bytearray(RUNNING_FRAME))
    assert sensor.native_value == 3.6
    assert sensor.native_unit_of_measurement == "km/h"


def test_belt_state_sensor_values_are_valid_options(hass):
    device = make_device(hass)
    sensor = BeltStateSensor(device)
    assert sensor.native_value is None
    for frame, expected in ((STANDBY_FRAME, "standby"), (IDLE_FRAME, "idle"), (STARTING_FRAME, "starting"), (RUNNING_FRAME, "running")):
        device._async_notification(None, bytearray(frame))
        assert sensor.native_value == expected and expected in BELT_STATES


def test_session_time_sensor(hass):
    device = make_device(hass)
    sensor = SessionTimeSensor(device)
    assert sensor.native_value is None
    device._async_notification(None, bytearray(IDLE_FRAME))
    assert sensor.native_value == 21


def test_steps_sensor_reads_the_pads_counter(hass):
    device = make_device(hass)
    steps = StepsSensor(device)
    assert steps.native_value is None
    device._async_notification(None, bytearray(WALKING_FRAME))
    assert steps.native_value == 45


def test_distance_and_calories_are_modelled_not_the_pads_counters(hass):
    device = make_device(hass)
    device.weight_kg = 70
    distance, calories = DistanceSensor(device), CaloriesSensor(device)
    device._async_notification(None, bytearray(status_frame(seconds=0, speed=2.0)))
    device._async_notification(None, bytearray(status_frame(seconds=60, speed=2.0)))
    assert distance.native_value == 33.3
    assert calories.native_value == 2.39
    assert distance.native_unit_of_measurement == "m" and calories.native_unit_of_measurement == "kcal"


def test_unique_ids_are_stable_and_distinct(hass):
    device = make_device(hass)
    entities = (
        SpeedSensor(device),
        BeltStateSensor(device),
        SessionTimeSensor(device),
        StepsSensor(device),
        DistanceSensor(device),
        CaloriesSensor(device),
    )
    ids = [e.unique_id for e in entities]
    assert ids == [f"{ADDRESS}_{k}" for k in ("speed", "belt_state", "session_time", "steps", "distance", "calories")]


async def test_setup_creates_all_entities(hass):
    entry = MagicMock()
    entry.runtime_data = make_device(hass)
    added = []
    await async_setup_entry(hass, entry, lambda entities: added.extend(entities))
    assert len(added) == 6


async def test_entity_follows_device_updates(hass):
    device = make_device(hass)
    sensor = SpeedSensor(device)
    sensor.async_write_ha_state = MagicMock()
    sensor.async_on_remove = MagicMock()
    await sensor.async_added_to_hass()
    device._async_notification(None, bytearray(RUNNING_FRAME))
    sensor.async_write_ha_state.assert_called()
    await asyncio.sleep(0)
