"""Sensors for the Kingsmith WalkingPad."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfLength, UnitOfSpeed, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import WalkingPadConfigEntry
from .const import DOMAIN
from .coordinator import WalkingPadDevice

BELT_STATES = ["standby", "idle", "starting", "running", "stopping"]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WalkingPadConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    device = entry.runtime_data
    async_add_entities(
        [
            SpeedSensor(device),
            BeltStateSensor(device),
            SessionTimeSensor(device),
            StepsSensor(device),
            DistanceSensor(device),
            CaloriesSensor(device),
        ]
    )


class WalkingPadEntity(SensorEntity):
    """Base class: push updates from the device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, device: WalkingPadDevice) -> None:
        self._device = device
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device.address)},
            name=device.name,
            manufacturer="Kingsmith",
            model="WalkingPad",
        )

    @property
    def available(self) -> bool:
        """Unavailable until the pad has answered on a live link."""
        return self._device.connected and self._device.status is not None

    async def async_added_to_hass(self) -> None:
        """Subscribe to device updates."""
        self.async_on_remove(self._device.async_add_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()


class SpeedSensor(WalkingPadEntity):
    """Current belt speed."""

    _attr_device_class = SensorDeviceClass.SPEED
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfSpeed.KILOMETERS_PER_HOUR
    _attr_translation_key = "speed"
    _attr_suggested_display_precision = 1

    def __init__(self, device: WalkingPadDevice) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_speed"

    @property
    def native_value(self) -> float | None:
        """Belt speed in km/h."""
        status = self._device.status
        return status.speed if status else None


class BeltStateSensor(WalkingPadEntity):
    """standby, idle, starting (countdown), running or stopping."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = BELT_STATES
    _attr_translation_key = "belt_state"

    def __init__(self, device: WalkingPadDevice) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_belt_state"

    @property
    def native_value(self) -> str | None:
        """State name, None for a state not seen before."""
        status = self._device.status
        return status.state_name if status else None


class SessionTimeSensor(WalkingPadEntity):
    """Seconds the pad counted for the current session."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_translation_key = "session_time"

    def __init__(self, device: WalkingPadDevice) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_session_time"

    @property
    def native_value(self) -> int | None:
        """Session time in seconds, kept by the pad after the belt stops."""
        status = self._device.status
        return status.seconds if status else None


class StepsSensor(WalkingPadEntity):
    """Steps counted by the pad in the current session."""

    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = "steps"
    _attr_translation_key = "steps"

    def __init__(self, device: WalkingPadDevice) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_steps"

    @property
    def native_value(self) -> int | None:
        """Steps, reset by the pad when a new session starts."""
        status = self._device.status
        return status.steps if status else None


class DistanceSensor(WalkingPadEntity):
    """Distance of the current session, worked out from the speed and the pad's session clock.

    The pad also counts distance, but in a unit that was not confirmed, so it is not used.
    """

    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfLength.METERS
    _attr_suggested_unit_of_measurement = UnitOfLength.KILOMETERS
    _attr_suggested_display_precision = 2
    _attr_translation_key = "distance"

    def __init__(self, device: WalkingPadDevice) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_distance"

    @property
    def native_value(self) -> float:
        """Metres walked since the session started (or since Home Assistant connected)."""
        return round(self._device.distance_m, 1)


class CaloriesSensor(WalkingPadEntity):
    """Estimated energy use of the current session, from the speed and the configured body weight."""

    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = "kcal"
    _attr_suggested_display_precision = 1
    _attr_translation_key = "calories"

    def __init__(self, device: WalkingPadDevice) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_calories"

    @property
    def native_value(self) -> float:
        """Estimated kcal since the session started (or since Home Assistant connected)."""
        return round(self._device.calories, 2)
