"""Blocked proxies: the device never connects through a proxy listed in its options.

2026-12-02: a watch at the edge of the balcony proxies' range timed out there five times, and each time an
EcoFlow battery on the same proxy lost its link at that very moment.

The coordinator is loaded against small stand-ins for Home Assistant and bleak, so these tests run without
either installed, and drive the real reconnect loop.
"""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

INTEGRATION = Path(__file__).parents[1] / "custom_components" / "kingsmith"
DEVICE_CLASS = "WalkingPadDevice"

SOLAR = "98:A3:16:9C:69:62"
SOLAR_2 = "98:A3:16:9D:1C:A2"
RACK = "F0:F5:BD:27:58:D6"
BOILER = "48:27:E2:B5:50:1E"
BALCONY = frozenset({SOLAR, SOLAR_2})
ADDRESS = "82:20:00:03:57:48"


def _path(source: str, name: str, rssi: int, free: bool = True) -> SimpleNamespace:
    """One entry of what `async_scanner_devices_by_address` returns: a proxy that hears the device."""
    scanner = SimpleNamespace(source=source, name=name, connector=SimpleNamespace(can_connect=lambda: free))
    return SimpleNamespace(
        scanner=scanner,
        advertisement=SimpleNamespace(rssi=rssi),
        score_connection_path=lambda _diff, rssi=rssi: rssi,
    )


class _Client:
    def __init__(self, source: str | None) -> None:
        self._connected_scanner = None if source is None else SimpleNamespace(source=source)
        self.disconnected = False

    async def start_notify(self, *_args) -> None:
        return None

    async def read_gatt_char(self, _uuid) -> bytes:
        return b"\x50"

    async def write_gatt_char(self, *_args, **_kwargs) -> None:
        return None

    async def disconnect(self) -> None:
        self.disconnected = True


@pytest.fixture
def world(monkeypatch):
    """Stand-ins for Home Assistant and bleak, and the integration's coordinator loaded against them."""
    world = SimpleNamespace(paths=[], attempts=[], clients=[], connect_via=None)

    def module(name: str, **attrs) -> ModuleType:
        mod = ModuleType(name)
        mod.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, mod)
        return mod

    async def establish_connection(_cls, _device, _name, _disconnected=None, **kwargs):
        world.attempts.append(kwargs)
        client = _Client(world.connect_via)
        world.clients.append(client)
        return client

    bluetooth = module(
        "homeassistant.components.bluetooth",
        async_scanner_devices_by_address=lambda _hass, _address, connectable: list(world.paths),
        async_ble_device_from_address=lambda _hass, address, connectable: SimpleNamespace(address=address),
        async_current_scanners=lambda _hass: [],
        BluetoothServiceInfoBleak=object,
        BluetoothChange=object,
    )
    module("homeassistant", components=module("homeassistant.components", bluetooth=bluetooth))
    module("homeassistant.core", CALLBACK_TYPE=object, HomeAssistant=object, callback=lambda func: func)
    module("homeassistant.exceptions", HomeAssistantError=Exception)
    module(
        "homeassistant.helpers",
        device_registry=module("homeassistant.helpers.device_registry"),
        event=module("homeassistant.helpers.event", async_track_time_interval=lambda *_args: lambda: None),
    )
    module("bleak", BleakClient=object)
    module("bleak.backends")
    module("bleak.backends.device", BLEDevice=object)
    module(
        "bleak_retry_connector",
        BleakClientWithServiceCache=object,
        establish_connection=establish_connection,
    )

    package = module("_integration_under_test", __path__=[str(INTEGRATION)])
    for name in [n for n in sys.modules if n.startswith(f"{package.__name__}.")]:
        monkeypatch.delitem(sys.modules, name)
    coordinator = importlib.import_module(f"{package.__name__}.coordinator")
    monkeypatch.setattr(coordinator, "_BLOCKED_RECHECK_SECONDS", 0.01)
    monkeypatch.setattr(coordinator, "_RECONNECT_MIN_SECONDS", 0.01)

    hass = SimpleNamespace(async_create_background_task=lambda coro, _name: asyncio.create_task(coro))
    world.device = getattr(coordinator, DEVICE_CLASS)(hass, ADDRESS, "KS-HC-BR2C")
    world.guard = importlib.import_module(f"{package.__name__}.proxy_guard")
    yield world
    world.device._stopping = True
    if (task := world.device._reconnect_task) is not None:
        task.cancel()


async def _settle(world, until=lambda: False, seconds: float = 1.0) -> None:
    for _ in range(int(seconds / 0.01)):
        if until():
            return
        await asyncio.sleep(0.01)


async def test_holds_back_while_a_balcony_proxy_is_the_path(world):
    """14:28:05: only esp32_solar_2 heard the watch, so Home Assistant would have connected through it"""
    world.device.blocked_proxies = BALCONY
    world.paths = [_path(SOLAR_2, "esp32_solar_2", -90)]

    world.device._ensure_connecting()
    await _settle(world, seconds=0.2)

    assert world.attempts == []
    assert world.device._held_back_by == "esp32_solar_2"


async def test_connects_once_another_proxy_is_the_path(world):
    world.device.blocked_proxies = BALCONY
    world.paths = [_path(SOLAR_2, "esp32_solar_2", -90)]
    world.connect_via = RACK
    world.device._ensure_connecting()
    await _settle(world, seconds=0.1)

    world.paths.append(_path(RACK, "esphome-web-2758d4", -81))
    await _settle(world, until=lambda: world.device.connected)

    assert world.device.connected
    assert world.attempts == [{"ble_device_callback": world.attempts[0]["ble_device_callback"], "max_attempts": 1}]
    assert world.device._held_back_by is None


async def test_drops_a_link_that_went_through_a_balcony_proxy_after_all(world):
    world.device.blocked_proxies = BALCONY
    world.paths = [_path(RACK, "esphome-web-2758d4", -81)]
    world.connect_via = SOLAR

    world.device._ensure_connecting()
    await _settle(world, until=lambda: len(world.clients) >= 2)

    assert not world.device.connected
    assert world.clients[0].disconnected


async def test_without_blocked_proxies_nothing_changes(world):
    world.paths = [_path(SOLAR_2, "esp32_solar_2", -90)]
    world.connect_via = SOLAR_2

    world.device._ensure_connecting()
    await _settle(world, until=lambda: world.device.connected)

    assert world.device.connected
    assert "max_attempts" not in world.attempts[0]


def test_a_full_proxy_is_passed_over_like_home_assistant_does(world):
    world.paths = [
        _path(RACK, "esphome-web-2758d4", -60, free=False),
        _path(SOLAR, "esp32-ecoflow-solar", -85),
    ]

    assert world.guard.blocked_best_path(None, ADDRESS, BALCONY) == "esp32-ecoflow-solar"


def test_the_strongest_free_path_decides(world):
    world.paths = [_path(SOLAR, "esp32-ecoflow-solar", -88), _path(BOILER, "esphome-web-b5501c", -70)]

    assert world.guard.blocked_best_path(None, ADDRESS, BALCONY) is None


def test_nobody_hears_the_device(world):
    assert world.guard.blocked_best_path(None, ADDRESS, BALCONY) is None


@pytest.mark.parametrize(
    ("client", "source"),
    [
        (SimpleNamespace(_connected_scanner=SimpleNamespace(source=SOLAR)), SOLAR),
        (SimpleNamespace(_backend=SimpleNamespace(_source=RACK)), RACK),
        (SimpleNamespace(), None),
    ],
)
def test_connected_source(world, client, source):
    assert world.guard.connected_source(client) == source
