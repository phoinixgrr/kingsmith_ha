"""Wire protocol of the Kingsmith WalkingPad family (Wi-linktech, service 0xFE00).

Commands go to the FE02 characteristic (write without response), replies and
events arrive on FE01 (notify). Both directions use

    <header> <cmd> <payload...> <crc> FD

with header ``F7`` for commands and ``F8`` for replies. ``crc`` is the sum of
the bytes between the header and the crc, modulo 256. This module
decodes the status reply, and builds the three control commands the vendor app uses.
"""

from __future__ import annotations

from dataclasses import dataclass

CMD_HEADER = 0xF7
REPLY_HEADER = 0xF8
END = 0xFD

CMD_STATUS = 0xA2

# Control commands are all ``F7 A2 <b2> <b3>``.
SUB_SET_SPEED = 0x01
SUB_SET_MODE = 0x02
SUB_START_STOP = 0x04

MODE_MANUAL = 1
MODE_STANDBY = 2

# Speed range accepted by this integration, in km/h. The pad reports 12.0 (0x78 tenths) as its maximum in its
# parameters reply.
MIN_SPEED_KMH = 1.0
MAX_SPEED_KMH = 12.0

STATUS_LENGTH = 20
# Longest frame seen is 20 bytes. Anything piling up beyond this is noise.
MAX_BUFFER = 64

# Belt state as seen on the wire (WLT6200).
STATE_IDLE = 0
STATE_RUNNING = 1
STATE_STANDBY = 4
STATE_STOPPING = 3  # seen once, while the belt slowed down after a stop
STATES_STARTING = (6, 7, 8, 9)  # countdown 9, 8, 7, 6 before the belt moves


def crc(body: bytes) -> int:
    """Sum of the bytes between header and crc."""
    return sum(body) & 0xFF


def build(cmd: int, payload: bytes = b"") -> bytes:
    """Build a command frame."""
    body = bytes([cmd]) + payload
    return bytes([CMD_HEADER]) + body + bytes([crc(body), END])


def request_status() -> bytes:
    """Ask for the current state: ``F7 A2 00 00 A2 FD``."""
    return build(CMD_STATUS, b"\x00\x00")


def wake() -> bytes:
    """Switch the pad to manual mode, which wakes it from standby: ``F7 A2 02 01 A5 FD``."""
    return build(CMD_STATUS, bytes([SUB_SET_MODE, MODE_MANUAL]))


def toggle_belt() -> bytes:
    """Start the belt, or stop it when it runs: ``F7 A2 04 01 A7 FD``.

    The pad has one command for both, so it is a toggle. Never send it twice in a row without checking the state.
    """
    return build(CMD_STATUS, bytes([SUB_START_STOP, 0x01]))


def set_speed(kmh: float) -> bytes:
    """Set the belt speed in km/h, in steps of 0.1: ``F7 A2 01 <tenths> crc FD``."""
    if not MIN_SPEED_KMH <= kmh <= MAX_SPEED_KMH:
        raise ValueError(f"speed must be between {MIN_SPEED_KMH} and {MAX_SPEED_KMH} km/h")
    return build(CMD_STATUS, bytes([SUB_SET_SPEED, round(kmh * 10)]))


@dataclass(frozen=True)
class Status:
    """Reply to the status request."""

    state: int
    speed: float
    mode: int
    seconds: int
    distance_raw: int  # units of 10 m, inferred from one session
    steps: int
    unknown_14: int  # meaning not known, see docs/protocol.md

    @property
    def state_name(self) -> str | None:
        """standby, idle, starting, running or stopping. None for a state not seen yet."""
        if self.state == STATE_STANDBY:
            return "standby"
        if self.state == STATE_STOPPING:
            return "stopping"
        if self.state == STATE_IDLE:
            return "idle"
        if self.state == STATE_RUNNING:
            return "running"
        if self.state in STATES_STARTING:
            return "starting"
        return None


class FrameParser:
    """Reassemble frames that notifications split or glue together."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, data: bytes) -> list[bytes]:
        """Add a chunk and return every complete, valid frame in it."""
        self._buf += data
        frames: list[bytes] = []
        while (frame := self._extract()) is not None:
            frames.append(frame)
        if len(self._buf) > MAX_BUFFER:
            del self._buf[:-MAX_BUFFER]
        return frames

    def _extract(self) -> bytes | None:
        """Take the first valid frame off the buffer.

        A corrupted frame has no valid end, so every header in the buffer is
        tried in turn: the stale bytes before the first one that completes are
        dropped, and the stream recovers on the next good frame.
        """
        start = self._buf.find(REPLY_HEADER)
        while start >= 0:
            if (end := self._find_end(start)) is not None:
                frame = bytes(self._buf[start : end + 1])
                del self._buf[: end + 1]
                return frame
            start = self._buf.find(REPLY_HEADER, start + 1)
        # nothing complete yet: keep from the first header, a partial frame may follow
        first = self._buf.find(REPLY_HEADER)
        if first < 0:
            self._buf.clear()
        else:
            del self._buf[:first]
        return None

    def _find_end(self, start: int) -> int | None:
        """Index of the ``FD`` that closes the frame starting at ``start``.

        ``FD`` can also be a data byte, so a candidate end is accepted only
        when the byte before it is the matching crc.
        """
        buf = self._buf
        for end in range(start + 3, len(buf)):
            if buf[end] == END and crc(bytes(buf[start + 1 : end - 1])) == buf[end - 1]:
                return end
        return None


def decode_status(frame: bytes) -> Status | None:
    """Decode a status reply, or None for any other frame."""
    if len(frame) != STATUS_LENGTH or frame[0] != REPLY_HEADER or frame[1] != CMD_STATUS:
        return None
    return Status(
        state=frame[2],
        speed=frame[3] / 10,
        mode=frame[4],
        seconds=int.from_bytes(frame[5:8], "big"),
        distance_raw=int.from_bytes(frame[8:11], "big"),
        steps=int.from_bytes(frame[11:14], "big"),
        unknown_14=frame[14],
    )
