"""Tests for the control commands, against a simulated pad."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.kingsmith import coordinator as mod
from custom_components.kingsmith.coordinator import WalkingPadDevice
from custom_components.kingsmith.protocol import request_status, set_speed, toggle_belt, wake

from .conftest import ADDRESS, status_frame


class FakePad:
    """Answers writes the way the real pad did: wake leaves standby, the toggle starts or stops the belt."""

    def __init__(self, device: WalkingPadDevice, state: int, mode: int = 1, responsive: bool = True) -> None:
        self.device = device
        self.state, self.mode, self.responsive = state, mode, responsive
        self.writes: list[bytes] = []
        device.connected = True
        device._client = MagicMock()
        device._client.write_gatt_char = AsyncMock(side_effect=self.write)
        self.publish()

    def publish(self) -> None:
        self.device._async_notification(None, bytearray(status_frame(state=self.state, mode=self.mode, speed=2.0)))

    async def write(self, uuid, frame, response=False) -> None:
        self.writes.append(frame)
        if not self.responsive:
            return
        if frame == wake():
            self.mode = 1
            self.state = 0
        elif frame == toggle_belt():
            self.state = 1 if self.state == 0 else 0
        self.publish()

    def commands(self) -> list[bytes]:
        return [w for w in self.writes if w != request_status()]


@pytest.fixture
def device(hass):
    return WalkingPadDevice(hass, ADDRESS, "KS-HC-BR2C 5748")


@pytest.fixture(autouse=True)
def fast_sleep():
    with patch.object(mod.asyncio, "sleep", AsyncMock()):
        yield


async def test_commands_need_a_connection(device):
    for call in (device.async_wake, device.async_start_belt, device.async_stop_belt):
        with pytest.raises(HomeAssistantError, match="not connected"):
            await call()
    with pytest.raises(HomeAssistantError, match="not connected"):
        await device.async_set_speed(2.0)


async def test_wake_leaves_standby_and_does_not_start_the_belt(device):
    pad = FakePad(device, state=4, mode=2)
    await device.async_wake()
    assert pad.commands() == [wake()]
    assert device.status.mode == 1 and device.status.state == 0


async def test_wake_does_nothing_when_awake(device):
    pad = FakePad(device, state=0)
    await device.async_wake()
    assert pad.commands() == []


async def test_wake_reports_a_pad_that_does_not_answer(device):
    FakePad(device, state=4, mode=2, responsive=False)
    with pytest.raises(HomeAssistantError, match="did not wake"):
        await device.async_wake()


async def test_start_from_idle_sends_one_toggle(device):
    pad = FakePad(device, state=0)
    await device.async_start_belt()
    assert pad.commands() == [toggle_belt()]
    assert device.status.state == 1


async def test_start_from_standby_wakes_first_then_toggles_once(device):
    pad = FakePad(device, state=4, mode=2)
    await device.async_start_belt()
    assert pad.commands() == [wake(), toggle_belt()]


async def test_start_does_nothing_when_already_running_or_starting(device):
    for state in (1, 9, 8, 7, 6):
        pad = FakePad(device, state=state)
        await device.async_start_belt()
        assert pad.commands() == []


async def test_start_refuses_while_the_belt_is_stopping(device):
    pad = FakePad(device, state=3)
    with pytest.raises(HomeAssistantError, match="busy"):
        await device.async_start_belt()
    assert pad.commands() == []


async def test_a_start_that_does_not_take_is_not_repeated(device):
    pad = FakePad(device, state=0, responsive=False)
    with pytest.raises(HomeAssistantError, match="did not start"):
        await device.async_start_belt()
    assert pad.commands() == [toggle_belt()]


async def test_stop_sends_one_toggle_when_running(device):
    pad = FakePad(device, state=1)
    await device.async_stop_belt()
    assert pad.commands() == [toggle_belt()]
    assert device.status.state == 0


async def test_stop_does_nothing_when_not_running(device):
    for state in (0, 3, 4):
        pad = FakePad(device, state=state, mode=2 if state == 4 else 1)
        await device.async_stop_belt()
        assert pad.commands() == []


async def test_stop_refuses_during_the_start_countdown(device):
    """A toggle now could start the belt again, so nothing is sent."""
    pad = FakePad(device, state=8)
    with pytest.raises(HomeAssistantError, match="still starting"):
        await device.async_stop_belt()
    assert pad.commands() == []


async def test_a_stop_that_does_not_take_is_not_repeated(device):
    pad = FakePad(device, state=1, responsive=False)
    with pytest.raises(HomeAssistantError, match="not told again"):
        await device.async_stop_belt()
    assert pad.commands() == [toggle_belt()]


async def test_set_speed_while_running(device):
    pad = FakePad(device, state=1)
    await device.async_set_speed(2.4)
    assert pad.commands() == [set_speed(2.4)]


async def test_set_speed_needs_a_running_belt(device):
    for state in (0, 4, 9, 3):
        pad = FakePad(device, state=state)
        with pytest.raises(HomeAssistantError, match="Start the belt"):
            await device.async_set_speed(2.0)
        assert pad.commands() == []


async def test_set_speed_rejects_values_out_of_range_without_sending(device):
    pad = FakePad(device, state=1)
    for bad in (0.5, 12.5):
        with pytest.raises(HomeAssistantError, match="between"):
            await device.async_set_speed(bad)
    assert pad.commands() == []


async def test_a_failed_write_is_reported_and_not_retried(device):
    pad = FakePad(device, state=0)
    device._client.write_gatt_char = AsyncMock(side_effect=RuntimeError("link lost"))
    with pytest.raises(HomeAssistantError, match="Could not send"):
        await device.async_start_belt()
    assert device._client.write_gatt_char.await_count == 1


async def test_commands_are_serialised(device):
    """Two quick start requests must not send two toggles."""
    import asyncio

    pad = FakePad(device, state=0)
    await asyncio.gather(device.async_start_belt(), device.async_start_belt())
    assert pad.commands() == [toggle_belt()]
