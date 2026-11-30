"""Belt switch for the Kingsmith WalkingPad."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import WalkingPadConfigEntry
from .coordinator import WalkingPadDevice
from .entity import WalkingPadControlEntity
from .protocol import STATE_RUNNING, STATES_STARTING


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WalkingPadConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switch."""
    async_add_entities([BeltSwitch(entry.runtime_data)])


class BeltSwitch(WalkingPadControlEntity, SwitchEntity):
    """Start and stop the belt.

    Turning it on wakes the pad if needed and starts the belt after the pad's own countdown of about four
    seconds, at the pad's start speed. Someone has to be on the belt: the pad stops by itself when nobody is.
    """

    _attr_translation_key = "belt"

    def __init__(self, device: WalkingPadDevice) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_belt"

    @property
    def is_on(self) -> bool | None:
        """On while the belt is starting or running."""
        status = self._device.status
        if status is None:
            return None
        return status.state == STATE_RUNNING or status.state in STATES_STARTING

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start the belt."""
        await self._device.async_start_belt()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop the belt."""
        await self._device.async_stop_belt()
