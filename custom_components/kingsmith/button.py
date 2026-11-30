"""Wake button for the Kingsmith WalkingPad."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import WalkingPadConfigEntry
from .coordinator import WalkingPadDevice
from .entity import WalkingPadControlEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WalkingPadConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the button."""
    async_add_entities([WakeButton(entry.runtime_data)])


class WakeButton(WalkingPadControlEntity, ButtonEntity):
    """Wake the pad from standby. The belt does not move."""

    _attr_translation_key = "wake"

    def __init__(self, device: WalkingPadDevice) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_wake"

    async def async_press(self) -> None:
        """Wake the pad."""
        await self._device.async_wake()
