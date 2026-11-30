"""Tests for the connection handling."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.kingsmith import coordinator as mod
from custom_components.kingsmith.coordinator import WalkingPadDevice
from custom_components.kingsmith.protocol import request_status

from .conftest import ADDRESS, EVENT_FRAME, IDLE_FRAME, RUNNING_FRAME


@pytest.fixture
def device(hass):
    return WalkingPadDevice(hass, ADDRESS, "KS-HC-BR2C 5748")


def fake_client() -> MagicMock:
    client = MagicMock()
    client.start_notify = AsyncMock()
    client.write_gatt_char = AsyncMock()
    client.disconnect = AsyncMock()

    async def read(uuid):
        return {mod.MODEL_UUID: b"WLT6200", mod.FIRMWARE_UUID: b"100.00.01"}[uuid]

    client.read_gatt_char = AsyncMock(side_effect=read)
    return client


def test_notifications_update_status(device):
    device._async_notification(None, bytearray(RUNNING_FRAME))
    assert device.status.speed == 3.6 and device.status.state_name == "running"
    device._async_notification(None, bytearray(IDLE_FRAME))
    assert device.status.state_name == "idle"


def test_events_do_not_change_the_status(device):
    device._async_notification(None, bytearray(RUNNING_FRAME))
    device._async_notification(None, bytearray(EVENT_FRAME))
    assert device.status.speed == 3.6


def test_listeners_are_called_and_removable(device):
    calls = []
    remove = device.async_add_listener(lambda: calls.append(1))
    device._async_notification(None, bytearray(RUNNING_FRAME))
    assert calls == [1]
    remove()
    device._async_notification(None, bytearray(RUNNING_FRAME))
    assert calls == [1]


async def test_connect_reads_info_and_asks_for_status(device):
    client = fake_client()
    registry = MagicMock()
    other = MagicMock(id="other", identifiers={("kingsmith", "11:22:33:44:55:66")})
    ours = MagicMock(id="dev1", identifiers={("kingsmith", ADDRESS)})
    device.entry_id = "entry1"
    with (
        patch.object(mod, "establish_connection", AsyncMock(return_value=client)),
        patch.object(mod, "bluetooth"),
        patch.object(mod.dr, "async_get", return_value=registry),
        patch.object(mod.dr, "async_entries_for_config_entry", return_value=[other, ours]) as entries,
    ):
        assert await device._async_connect(MagicMock()) is True
    assert device.connected
    assert device.model == "WLT6200" and device.firmware == "100.00.01"
    entries.assert_called_once_with(registry, "entry1")
    registry.async_update_device.assert_called_once_with("dev1", model="WLT6200", sw_version="100.00.01")
    client.start_notify.assert_awaited_once()
    writes = [c.args[1] for c in client.write_gatt_char.await_args_list]
    assert writes == [request_status()]


async def test_unreadable_device_info_does_not_stop_the_connection(device):
    client = fake_client()
    client.read_gatt_char.side_effect = RuntimeError("no dis")
    registry = MagicMock()
    device.entry_id = "entry1"
    with (
        patch.object(mod, "establish_connection", AsyncMock(return_value=client)),
        patch.object(mod, "bluetooth"),
        patch.object(mod.dr, "async_get", return_value=registry),
        patch.object(mod.dr, "async_entries_for_config_entry", return_value=[]),
    ):
        assert await device._async_connect(MagicMock()) is True
    assert device.connected and device.model is None and device.firmware is None
    registry.async_update_device.assert_not_called()


async def test_failed_connect_returns_false_and_disconnects(device):
    client = fake_client()
    client.start_notify.side_effect = RuntimeError("boom")
    with patch.object(mod, "establish_connection", AsyncMock(return_value=client)), patch.object(mod, "bluetooth"):
        assert await device._async_connect(MagicMock()) is False
    assert not device.connected
    client.disconnect.assert_awaited_once()


async def test_poll_requests_status_only_while_connected(device):
    device._client = fake_client()
    await device._async_poll(None)
    device._client.write_gatt_char.assert_not_awaited()
    device.connected = True
    await device._async_poll(None)
    device._client.write_gatt_char.assert_awaited_once_with(mod.WRITE_UUID, request_status(), response=False)


async def test_failed_write_is_swallowed(device):
    device._client = fake_client()
    device._client.write_gatt_char.side_effect = RuntimeError("gone")
    await device._async_write(request_status())


async def test_write_without_a_client_is_a_noop(device):
    await device._async_write(request_status())


async def test_only_status_requests_are_ever_sent(device):
    """The integration is read only: nothing but the status poll goes out."""
    client = fake_client()
    with (
        patch.object(mod, "establish_connection", AsyncMock(return_value=client)),
        patch.object(mod, "bluetooth"),
        patch.object(mod.dr, "async_get", return_value=MagicMock()),
    ):
        await device._async_connect(MagicMock())
    device.connected = True
    await device._async_poll(None)
    assert {c.args[1] for c in client.write_gatt_char.await_args_list} == {request_status()}


async def test_reconnect_loop_backs_off_exponentially(device):
    sleeps: list[float] = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    attempts = iter([False, False, False, False, True])

    async def fake_connect(_):
        ok = next(attempts)
        device.connected = ok
        return ok

    device._async_connect = fake_connect
    with patch.object(mod, "bluetooth"), patch.object(mod.asyncio, "sleep", fake_sleep):
        await device._async_reconnect_loop()
    assert sleeps == [2, 4, 8, 16]


async def test_backoff_is_capped(device):
    sleeps: list[float] = []

    async def fake_sleep(delay):
        sleeps.append(delay)
        if len(sleeps) == 8:
            device._stopping = True

    device._async_connect = AsyncMock(return_value=False)
    with patch.object(mod, "bluetooth"), patch.object(mod.asyncio, "sleep", fake_sleep):
        await device._async_reconnect_loop()
    assert max(sleeps) == 60


async def test_loop_waits_while_device_is_not_seen(device):
    device._async_connect = AsyncMock()
    stop = {"n": 0}

    async def fake_sleep(_):
        stop["n"] += 1
        device._stopping = stop["n"] >= 2

    with patch.object(mod, "bluetooth") as bt, patch.object(mod.asyncio, "sleep", fake_sleep):
        bt.async_ble_device_from_address.return_value = None
        await device._async_reconnect_loop()
    device._async_connect.assert_not_awaited()


async def test_disconnect_triggers_reconnect_and_clears_status(device):
    device.connected = True
    device._async_notification(None, bytearray(RUNNING_FRAME))
    started = []
    device._async_reconnect_loop = lambda: started.append(1) or asyncio.sleep(0)
    device._async_disconnected(MagicMock())
    await asyncio.sleep(0)
    assert not device.connected and device.status is None
    assert started == [1]


async def test_only_one_reconnect_loop_at_a_time(device):
    started = []

    async def loop():
        started.append(1)
        await asyncio.sleep(0.05)

    device._async_reconnect_loop = loop
    device._ensure_connecting()
    device._ensure_connecting()
    await asyncio.sleep(0)
    assert started == [1]
    device._reconnect_task.cancel()


async def test_no_reconnect_when_stopping_or_connected(device):
    device._async_reconnect_loop = AsyncMock()
    device._stopping = True
    device._ensure_connecting()
    device._stopping = False
    device.connected = True
    device._ensure_connecting()
    assert device._reconnect_task is None


async def test_watchdog_drops_a_silent_link(device):
    device.connected = True
    device._client = fake_client()
    device._last_frame = 0.0
    device._ensure_connecting = MagicMock()
    with patch.object(mod.time, "monotonic", return_value=1000.0):
        await device._async_watchdog(None)
    device._client.disconnect.assert_awaited_once()


async def test_watchdog_keeps_a_live_link(device):
    device.connected = True
    device._client = fake_client()
    device._last_frame = 995.0
    device._ensure_connecting = MagicMock()
    with patch.object(mod.time, "monotonic", return_value=1000.0):
        await device._async_watchdog(None)
    device._client.disconnect.assert_not_awaited()
    device._ensure_connecting.assert_called_once()


async def test_advertisement_triggers_a_connection_attempt(device):
    device._ensure_connecting = MagicMock()
    device._async_advertisement(MagicMock(), MagicMock())
    device._ensure_connecting.assert_called_once()


async def test_start_registers_callbacks_and_stop_unregisters(device):
    unsubs = [MagicMock(), MagicMock(), MagicMock()]
    device._async_reconnect_loop = AsyncMock()
    with (
        patch.object(mod, "bluetooth") as bt,
        patch.object(mod, "async_track_time_interval", side_effect=unsubs[1:]),
    ):
        bt.async_register_callback.return_value = unsubs[0]
        await device.async_start()
    assert len(device._unsub) == 3
    client = fake_client()
    device._client = client
    await device.async_stop()
    assert all(u.called for u in unsubs)
    client.disconnect.assert_awaited_once()


async def test_stop_cancels_loop_and_disconnects(device):
    client = fake_client()
    device._client = client
    device._reconnect_task = asyncio.get_running_loop().create_task(asyncio.sleep(10))
    await device.async_stop()
    await asyncio.sleep(0)
    assert device._reconnect_task.cancelled()
    client.disconnect.assert_awaited_once()


# --- modelled distance and calories -------------------------------------------------------------------------


def feed(device, **kwargs):
    from .conftest import status_frame

    device._async_notification(None, bytearray(status_frame(**kwargs)))


def test_distance_and_calories_follow_speed_and_session_clock(device):
    device.weight_kg = 70
    feed(device, seconds=0, speed=2.0)
    feed(device, seconds=60, speed=2.0)
    assert device.distance_m == pytest.approx(2.0 / 3.6 * 60)  # 33.3 m
    assert device.calories == pytest.approx(2.392, abs=0.001)


def test_speed_between_two_statuses_is_averaged(device):
    feed(device, seconds=0, speed=0.0)
    feed(device, seconds=10, speed=4.0)
    assert device.distance_m == pytest.approx(2.0 / 3.6 * 10)


def test_time_that_does_not_pass_adds_nothing(device):
    feed(device, seconds=5, speed=3.0)
    feed(device, seconds=5, speed=3.0)
    assert device.distance_m == 0 and device.calories == 0


def test_first_status_adds_nothing(device):
    feed(device, seconds=63, speed=0.0)
    assert device.distance_m == 0 and device.calories == 0


def test_new_session_starts_from_zero(device):
    feed(device, seconds=0, speed=2.0)
    feed(device, seconds=30, speed=2.0)
    assert device.distance_m > 0
    feed(device, seconds=0, speed=0.0)  # the pad's clock went back: new session
    assert device.distance_m == 0 and device.calories == 0
    feed(device, seconds=10, speed=2.0)
    # the new session started at 0 km/h, so the first ten seconds average 1 km/h
    assert device.distance_m == pytest.approx(1.0 / 3.6 * 10)


def test_totals_are_kept_after_the_belt_stops(device):
    feed(device, seconds=0, speed=2.0)
    feed(device, seconds=30, speed=2.0)
    total = device.distance_m
    feed(device, state=0, seconds=30, speed=0.0)  # idle, clock held
    assert device.distance_m == total


def test_weight_changes_the_calories(device):
    heavy = WalkingPadDevice(device.hass, ADDRESS, "x")
    heavy.weight_kg = 100
    device.weight_kg = 50
    for d in (device, heavy):
        feed(d, seconds=0, speed=3.0)
        feed(d, seconds=60, speed=3.0)
    assert heavy.calories == pytest.approx(2 * device.calories)


def test_registry_is_left_alone_without_a_config_entry(device):
    assert device.entry_id is None
    with patch.object(mod.dr, "async_get") as get:
        device._update_registry()
    get.assert_not_called()
