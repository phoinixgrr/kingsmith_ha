"""Binary sensors for the Kingsmith WalkingPad."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import WalkingPadConfigEntry
from .const import DOMAIN
from .coordinator import WalkingPadDevice
from .protocol import STATE_RUNNING


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WalkingPadConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    device = entry.runtime_data
    async_add_entities([RunningSensor(device), ConnectionSensor(device)])


class WalkingPadBinaryEntity(BinarySensorEntity):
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

    async def async_added_to_hass(self) -> None:
        """Subscribe to device updates."""
        self.async_on_remove(self._device.async_add_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()


class RunningSensor(WalkingPadBinaryEntity):
    """On while the belt is running."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_translation_key = "running"

    def __init__(self, device: WalkingPadDevice) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_running"

    @property
    def is_on(self) -> bool | None:
        """True while the belt runs."""
        status = self._device.status
        return None if status is None else status.state == STATE_RUNNING

    @property
    def available(self) -> bool:
        """Unavailable until the pad has answered on a live link."""
        return self._device.connected and self._device.status is not None


class ConnectionSensor(WalkingPadBinaryEntity):
    """Whether Home Assistant currently holds the Bluetooth link."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "connection"

    def __init__(self, device: WalkingPadDevice) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.address}_connection"

    @property
    def is_on(self) -> bool:
        """True while the link is up."""
        return self._device.connected
