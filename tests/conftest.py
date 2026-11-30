"""Shared fixtures for the WalkingPad integration tests."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ADDRESS = "AA:BB:CC:DD:57:48"

# Status replies captured from a real WLT6200 (see docs/protocol.md).
IDLE_FRAME = bytes.fromhex("f8a200000100001500000000000314000000cffd")  # stopped, session 21 s
STARTING_FRAME = bytes.fromhex("f8a209000100000c00000000000127000300e3fd")  # right after the start command
RUNNING_FRAME = bytes.fromhex("f8a201240100000e00000000000127000000fefd")  # belt ramping up, 3.6 km/h
SPEED_20_FRAME = bytes.fromhex("f8a201140100001200000000000214000000e0fd")  # 2.0 km/h, session 18 s
STANDBY_FRAME = bytes.fromhex("f8a204000200000000000000000014000000bcfd")  # pad asleep, mode 2, session cleared
WALKING_FRAME = bytes.fromhex("f8a201280100001c00000300002d01000000" "19fd")  # 4.0 km/h, 28 s, 45 steps, 30 m
EVENT_FRAME = bytes.fromhex("f8b2020c24e4fd")  # speed event, not a status reply


def status_frame(state: int = 1, speed: float = 2.0, seconds: int = 0, steps: int = 0, mode: int = 1) -> bytes:
    """A valid 20 byte status reply with the given values."""
    body = bytes([0xA2, state, round(speed * 10), mode]) + seconds.to_bytes(3, "big") + bytes(3) + steps.to_bytes(3, "big")
    body += bytes([1, 0, 0, 0])
    return bytes([0xF8]) + body + bytes([sum(body) & 0xFF, 0xFD])


@pytest.fixture
def hass() -> MagicMock:
    """A hass stand-in that really runs background tasks."""
    hass = MagicMock()

    def run(coro, name=None):
        try:
            return asyncio.get_running_loop().create_task(coro)
        except RuntimeError:  # sync test: nothing to run the task on
            coro.close()
            return MagicMock()

    hass.async_create_background_task.side_effect = run
    return hass
