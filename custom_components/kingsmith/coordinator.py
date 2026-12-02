"""Persistent BLE connection to a Kingsmith WalkingPad."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import timedelta
import logging
import time

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_track_time_interval

from .const import (
    DEFAULT_WEIGHT,
    DOMAIN,
    FIRMWARE_UUID,
    MODEL_UUID,
    NOTIFY_UUID,
    POLL_SECONDS,
    STALE_AFTER_SECONDS,
    WRITE_UUID,
)
from .energy import kcal_per_minute
from .protocol import (
    MODE_STANDBY,
    STATE_IDLE,
    STATE_RUNNING,
    STATES_STARTING,
    FrameParser,
    Status,
    decode_status,
    request_status,
    set_speed,
    toggle_belt,
    wake,
)
from .proxy_guard import blocked_best_path, connected_source

_LOGGER = logging.getLogger(__name__)

_WATCHDOG_INTERVAL = timedelta(seconds=10)
_RECONNECT_MIN_SECONDS = 2
_RECONNECT_MAX_SECONDS = 60
# While the path Home Assistant would pick is a blocked proxy, look again this often.
_BLOCKED_RECHECK_SECONDS = 5

# How long a command may take to show in the status, as (checks, seconds between checks).
_WAKE_WAIT = (16, 0.5)
_START_WAIT = (12, 0.5)
_STOP_WAIT = (24, 0.5)


class _BlockedProxyError(Exception):
    """The link opened through a proxy this device must not use."""


class WalkingPadDevice:
    """Keep one connection open, poll the status and fan it out to entities.

    The pad accepts a single BLE connection, so while Home Assistant holds it
    the phone app cannot connect. Disable the config entry to hand it back.
    It also sends the few control commands (wake, start or stop, speed), one at a time and never repeated: the
    start and stop command is a toggle, so a retry could undo what was just done.
    """

    def __init__(self, hass: HomeAssistant, address: str, name: str, entry_id: str | None = None) -> None:
        self.hass = hass
        self.address = address
        self.name = name
        self.entry_id = entry_id
        self.status: Status | None = None
        self.model: str | None = None
        self.firmware: str | None = None
        self.connected = False
        self.weight_kg: float = DEFAULT_WEIGHT
        # Sources of the Bluetooth proxies this device must never connect through (an option).
        self.blocked_proxies: frozenset[str] = frozenset()
        self._held_back_by: str | None = None
        # Modelled, not reported by the pad: integrated from the speed and the pad's own session clock.
        self.distance_m = 0.0
        self.calories = 0.0

        self._prev: Status | None = None
        self._client: BleakClient | None = None
        self._parser = FrameParser()
        self._listeners: list[Callable[[], None]] = []
        self._reconnect_task: asyncio.Task[None] | None = None
        self._last_frame = 0.0
        self._unsub: list[CALLBACK_TYPE] = []
        self._stopping = False
        self._command_lock = asyncio.Lock()

    @callback
    def async_add_listener(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Register an entity callback."""
        self._listeners.append(update)

        @callback
        def remove() -> None:
            self._listeners.remove(update)

        return remove

    @callback
    def _notify_listeners(self) -> None:
        for update in list(self._listeners):
            update()

    async def async_start(self) -> None:
        """Start watching for the device and keep it connected."""
        self._unsub.append(
            bluetooth.async_register_callback(
                self.hass,
                self._async_advertisement,
                bluetooth.BluetoothCallbackMatcher(address=self.address, connectable=True),
                bluetooth.BluetoothScanningMode.ACTIVE,
            )
        )
        self._unsub.append(async_track_time_interval(self.hass, self._async_watchdog, _WATCHDOG_INTERVAL))
        self._unsub.append(
            async_track_time_interval(self.hass, self._async_poll, timedelta(seconds=POLL_SECONDS))
        )
        self._ensure_connecting()

    async def async_stop(self) -> None:
        """Disconnect and stop reconnecting."""
        self._stopping = True
        for unsub in self._unsub:
            unsub()
        self._unsub.clear()
        if self._reconnect_task is not None:
            self._reconnect_task.cancel()
        if self._client is not None:
            await self._client.disconnect()

    @callback
    def _async_advertisement(
        self,
        service_info: bluetooth.BluetoothServiceInfoBleak,
        change: bluetooth.BluetoothChange,
    ) -> None:
        self._ensure_connecting()

    @callback
    def _ensure_connecting(self) -> None:
        """Make sure exactly one reconnect loop is running while disconnected.

        Advertisements alone are not enough: Home Assistant only delivers one
        when its content changed, so a pad that keeps sending the same packet
        would never trigger a reconnect.
        """
        if self._stopping or self.connected:
            return
        if self._reconnect_task is None or self._reconnect_task.done():
            self._reconnect_task = self.hass.async_create_background_task(
                self._async_reconnect_loop(), f"kingsmith reconnect {self.address}"
            )

    async def _async_reconnect_loop(self) -> None:
        """Connect, retrying with exponential backoff until it works."""
        delay = _RECONNECT_MIN_SECONDS
        while not self._stopping and not self.connected:
            if self._held_back():
                # Not an attempt, so the backoff does not grow.
                await asyncio.sleep(_BLOCKED_RECHECK_SECONDS)
                continue
            ble_device = bluetooth.async_ble_device_from_address(self.hass, self.address, connectable=True)
            if ble_device is not None and await self._async_connect(ble_device):
                return
            _LOGGER.debug("%s not connected, retrying in %ss", self.address, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, _RECONNECT_MAX_SECONDS)

    def _held_back(self) -> bool:
        """Whether the path Home Assistant would connect through right now is a blocked proxy."""
        proxy = blocked_best_path(self.hass, self.address, self.blocked_proxies)
        if proxy != self._held_back_by:
            if proxy is not None:
                _LOGGER.info("%s: not connecting through %s, a blocked proxy; waiting for another path", self.name, proxy)
            else:
                _LOGGER.info("%s: no longer held back by a blocked proxy", self.name)
            self._held_back_by = proxy
        return proxy is not None

    def _check_proxy(self, client: BleakClient) -> None:
        """Refuse a link that went through a blocked proxy after all (the path changed while connecting)."""
        if not self.blocked_proxies:
            return
        used = connected_source(client)
        if used is None:
            _LOGGER.debug("%s: cannot tell which proxy the link went through", self.name)
        elif used in self.blocked_proxies:
            _LOGGER.warning("%s: connected through blocked proxy %s, disconnecting", self.name, used)
            raise _BlockedProxyError(used)

    async def _async_connect(self, ble_device: BLEDevice) -> bool:
        """Open the link and ask for the first status. Returns True on success."""
        client: BleakClient | None = None
        try:
            client = await establish_connection(
                BleakClientWithServiceCache,
                ble_device,
                self.name,
                self._async_disconnected,
                ble_device_callback=lambda: bluetooth.async_ble_device_from_address(
                    self.hass, self.address, connectable=True
                )
                or ble_device,
                # Its own retries would each pick a path again, unchecked: retry from the loop instead.
                **({"max_attempts": 1} if self.blocked_proxies else {}),
            )
            self._check_proxy(client)
            self._parser = FrameParser()
            await client.start_notify(NOTIFY_UUID, self._async_notification)
            self._client = client
            self.connected = True
            self._last_frame = time.monotonic()
            await self._async_read_device_info(client)
            await client.write_gatt_char(WRITE_UUID, request_status(), response=False)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Connecting to %s failed: %s", self.address, err)
            if client is not None:
                await client.disconnect()
            self._set_disconnected()
            return False
        self._notify_listeners()
        return True

    async def _async_read_device_info(self, client: BleakClient) -> None:
        """Read model and firmware from the Device Information service."""
        for uuid, attr in ((MODEL_UUID, "model"), (FIRMWARE_UUID, "firmware")):
            try:
                value = bytes(await client.read_gatt_char(uuid)).decode("utf-8", "ignore").strip("\x00 ")
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Reading %s from %s failed: %s", attr, self.address, err)
                continue
            if value:
                setattr(self, attr, value)
        self._update_registry()

    @callback
    def _update_registry(self) -> None:
        """Show model and firmware on the device page."""
        if self.entry_id is None:
            return
        registry = dr.async_get(self.hass)
        identifier = (DOMAIN, self.address)
        device = next(
            (d for d in dr.async_entries_for_config_entry(registry, self.entry_id) if identifier in d.identifiers),
            None,
        )
        if device is None:
            return
        registry.async_update_device(device.id, model=self.model, sw_version=self.firmware)

    @callback
    def _async_disconnected(self, client: BleakClient) -> None:
        _LOGGER.debug("%s disconnected", self.address)
        self._set_disconnected()
        self._ensure_connecting()

    @callback
    def _set_disconnected(self) -> None:
        self.connected = False
        self._client = None
        self.status = None
        self._notify_listeners()

    def _async_notification(self, _: object, data: bytearray) -> None:
        for frame in self._parser.feed(bytes(data)):
            self._last_frame = time.monotonic()
            if (status := decode_status(frame)) is not None:
                self.status = status
                self._accumulate(status)
        self._notify_listeners()

    def _accumulate(self, status: Status) -> None:
        """Add the distance and energy of the time since the previous status.

        The pad's session clock decides how much time passed, so a gap in polling does not matter. When the clock
        goes back (a new session, or the pad woke from standby) the totals start again.
        """
        prev, self._prev = self._prev, status
        if prev is None:
            return
        if status.seconds < prev.seconds:
            self.distance_m = 0.0
            self.calories = 0.0
            return
        elapsed = status.seconds - prev.seconds
        speed = (prev.speed + status.speed) / 2
        self.distance_m += speed / 3.6 * elapsed
        self.calories += kcal_per_minute(speed, self.weight_kg) * elapsed / 60

    # --- control ---------------------------------------------------------------------------------------------

    def _require_status(self) -> Status:
        if not self.connected or self.status is None:
            raise HomeAssistantError("The walking pad is not connected")
        return self.status

    async def _async_command(self, frame: bytes) -> None:
        """Send a control command. Unlike the poll, a failure is reported, and the command is never retried."""
        if self._client is None:
            raise HomeAssistantError("The walking pad is not connected")
        try:
            await self._client.write_gatt_char(WRITE_UUID, frame, response=False)
        except Exception as err:  # noqa: BLE001
            raise HomeAssistantError(f"Could not send the command to the walking pad: {err}") from err

    async def _async_wait_for(self, predicate: Callable[[Status], bool], wait: tuple[int, float]) -> bool:
        """Ask for the status until ``predicate`` holds, or the wait is over."""
        checks, delay = wait
        for _ in range(checks):
            if self.status is not None and predicate(self.status):
                return True
            await self._async_write(request_status())
            await asyncio.sleep(delay)
        return self.status is not None and predicate(self.status)

    async def _async_wake_locked(self) -> None:
        status = self._require_status()
        if status.mode != MODE_STANDBY:
            return
        await self._async_command(wake())
        if not await self._async_wait_for(lambda s: s.mode != MODE_STANDBY, _WAKE_WAIT):
            raise HomeAssistantError("The walking pad did not wake up")

    async def async_wake(self) -> None:
        """Wake the pad from standby. Does nothing when it is awake. The belt does not move."""
        async with self._command_lock:
            await self._async_wake_locked()

    async def async_start_belt(self) -> None:
        """Start the belt, waking the pad first if needed. It starts after a countdown of about four seconds."""
        async with self._command_lock:
            status = self._require_status()
            if status.state == STATE_RUNNING or status.state in STATES_STARTING:
                return
            await self._async_wake_locked()
            if self._require_status().state != STATE_IDLE:
                raise HomeAssistantError("The belt is busy, try again in a moment")
            await self._async_command(toggle_belt())
            started = await self._async_wait_for(
                lambda s: s.state == STATE_RUNNING or s.state in STATES_STARTING, _START_WAIT
            )
            if not started:
                raise HomeAssistantError("The walking pad did not start the belt")

    async def async_stop_belt(self) -> None:
        """Stop the belt. Does nothing when it is not running."""
        async with self._command_lock:
            status = self._require_status()
            if status.state in STATES_STARTING:
                raise HomeAssistantError("The belt is still starting, wait until it runs before stopping it")
            if status.state != STATE_RUNNING:
                return
            await self._async_command(toggle_belt())
            if not await self._async_wait_for(lambda s: s.state != STATE_RUNNING, _STOP_WAIT):
                raise HomeAssistantError(
                    "The belt did not stop. It was not told again; stop it with the pad itself"
                )

    async def async_set_speed(self, kmh: float) -> None:
        """Set the belt speed while it runs."""
        try:
            frame = set_speed(kmh)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        async with self._command_lock:
            if self._require_status().state != STATE_RUNNING:
                raise HomeAssistantError("Start the belt before changing the speed")
            await self._async_command(frame)

    async def _async_write(self, frame: bytes) -> None:
        if self._client is None:
            return
        try:
            await self._client.write_gatt_char(WRITE_UUID, frame, response=False)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Write to %s failed: %s", self.address, err)

    async def _async_poll(self, _: object) -> None:
        if self.connected:
            await self._async_write(request_status())

    async def _async_watchdog(self, _: object) -> None:
        """Drop a link that stopped answering so it gets re-established."""
        self._ensure_connecting()
        if (
            self.connected
            and self._client is not None
            and time.monotonic() - self._last_frame > STALE_AFTER_SECONDS
        ):
            _LOGGER.debug("%s went quiet, reconnecting", self.address)
            await self._client.disconnect()
