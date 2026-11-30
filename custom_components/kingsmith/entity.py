"""Base class for the entities that control the pad."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .coordinator import WalkingPadDevice


class WalkingPadControlEntity(Entity):
    """Push updates from the device; available while the pad answers on a live link."""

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
