"""Speed setting for the Kingsmith WalkingPad."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import UnitOfSpeed
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import WalkingPadConfigEntry
from .coordinator import WalkingPadDevice
from .entity import WalkingPadControlEntity
from .protocol import MAX_SPEED_KMH, MIN_SPEED_KMH, STATE_RUNNING


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WalkingPadConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the number."""
    async_add_entities([SpeedNumber(entry.runtime_data)])


class SpeedNumber(WalkingPadControlEntity, NumberEntity):
    """Change the belt speed while it runs, 1 to 12 km/h."""

    _attr_device_class = NumberDeviceClass.SPEED
    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = MIN_SPEED_KMH
    _attr_native_max_value = MAX_SPEED_KMH
    _attr_native_step = 0.1
    _attr_native_unit_of_measurement = UnitOfSpeed.KILOMETERS_PER_HOUR
    _attr_translation_key = "set_speed"

    def __init__(self, device: WalkingPadDevice) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_set_speed"

    @property
    def native_value(self) -> float | None:
        """The belt speed while it runs, unknown otherwise."""
        status = self._device.status
        if status is None or status.state != STATE_RUNNING:
            return None
        return status.speed

    async def async_set_native_value(self, value: float) -> None:
        """Set the speed."""
        await self._device.async_set_speed(value)
