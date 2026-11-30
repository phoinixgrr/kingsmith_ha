"""Tests for the frame handling, using frames captured from a real pad."""

from __future__ import annotations

from custom_components.kingsmith.protocol import (
    MAX_BUFFER,
    FrameParser,
    build,
    crc,
    decode_status,
    request_status,
)

from .conftest import (
    EVENT_FRAME,
    IDLE_FRAME,
    RUNNING_FRAME,
    SPEED_20_FRAME,
    STANDBY_FRAME,
    STARTING_FRAME,
    WALKING_FRAME,
)


def test_status_request_matches_the_vendor_app():
    assert request_status() == bytes.fromhex("f7a20000a2fd")


def test_build_and_crc_match_captured_commands():
    # set speed 2.4 and 2.0 as sent by the vendor app
    assert build(0xA2, bytes([0x01, 0x18])) == bytes.fromhex("f7a20118bbfd")
    assert build(0xA2, bytes([0x01, 0x14])) == bytes.fromhex("f7a20114b7fd")
    assert crc(bytes.fromhex("a20401")) == 0xA7


def test_decode_idle_status():
    status = decode_status(IDLE_FRAME)
    assert status.state == 0 and status.state_name == "idle"
    assert status.speed == 0.0 and status.seconds == 21 and status.unknown_14 == 0x14


def test_decode_running_status():
    status = decode_status(RUNNING_FRAME)
    assert status.state == 1 and status.state_name == "running"
    assert status.speed == 3.6 and status.seconds == 14 and status.unknown_14 == 0x27


def test_decode_speed_and_session_time():
    status = decode_status(SPEED_20_FRAME)
    assert status.speed == 2.0 and status.seconds == 18


def test_decode_steps_and_distance_while_walking():
    status = decode_status(WALKING_FRAME)
    assert status.speed == 4.0 and status.seconds == 28
    assert status.steps == 45 and status.distance_raw == 3


def test_decode_standby_status():
    status = decode_status(STANDBY_FRAME)
    assert status.state == 4 and status.state_name == "standby"
    assert status.mode == 2 and status.seconds == 0 and status.speed == 0.0


def test_decode_starting_states():
    assert decode_status(STARTING_FRAME).state_name == "starting"


def test_every_step_of_the_start_countdown_is_starting():
    # seen live: 9, 8, 7, 6 and then 1 (running)
    for state in (9, 8, 7, 6):
        frame = bytearray(STARTING_FRAME)
        frame[2] = state
        frame[-2] = sum(frame[1:-2]) & 0xFF
        assert decode_status(bytes(frame)).state_name == "starting"


def test_stopping_state():
    frame = bytearray(RUNNING_FRAME)
    frame[2] = 0x03
    frame[-2] = sum(frame[1:-2]) & 0xFF
    assert decode_status(bytes(frame)).state_name == "stopping"


def test_unknown_state_has_no_name():
    frame = bytearray(RUNNING_FRAME)
    frame[2] = 0x05
    frame[-2] = sum(frame[1:-2]) & 0xFF
    assert decode_status(bytes(frame)).state_name is None


def test_other_frames_are_not_a_status():
    assert decode_status(EVENT_FRAME) is None
    assert decode_status(IDLE_FRAME[:-1]) is None
    assert decode_status(b"") is None


def test_parser_returns_a_whole_frame():
    assert FrameParser().feed(IDLE_FRAME) == [IDLE_FRAME]


def test_parser_splits_glued_frames():
    assert FrameParser().feed(RUNNING_FRAME + EVENT_FRAME) == [RUNNING_FRAME, EVENT_FRAME]


def test_parser_reassembles_a_split_frame():
    parser = FrameParser()
    assert parser.feed(IDLE_FRAME[:7]) == []
    assert parser.feed(IDLE_FRAME[7:]) == [IDLE_FRAME]


def test_parser_handles_fd_inside_the_data():
    # a real A6 reply holds an FD data byte before the real end of the frame
    frame = bytes.fromhex("f8a600003efd00782800021f00001e000000c0fd")
    parser = FrameParser()
    assert parser.feed(frame[:6]) == []
    assert parser.feed(frame[6:]) == [frame]


def test_parser_drops_garbage_before_a_frame():
    assert FrameParser().feed(b"\x00\x01\x02" + IDLE_FRAME) == [IDLE_FRAME]


def test_parser_skips_a_frame_with_a_bad_crc():
    bad = bytearray(IDLE_FRAME)
    bad[-2] ^= 0xFF
    parser = FrameParser()
    assert parser.feed(bytes(bad)) == []
    assert parser.feed(RUNNING_FRAME) == [RUNNING_FRAME]


def test_parser_recovers_when_a_bad_frame_is_followed_by_a_good_one_in_one_chunk():
    bad = bytearray(IDLE_FRAME)
    bad[5] ^= 0x40
    assert FrameParser().feed(bytes(bad) + RUNNING_FRAME) == [RUNNING_FRAME]


def test_parser_buffer_does_not_grow_without_bound():
    parser = FrameParser()
    for _ in range(100):
        parser.feed(b"\xf8" + b"\x01" * 15)
    assert len(parser._buf) <= MAX_BUFFER
    assert parser.feed(IDLE_FRAME) == [IDLE_FRAME]


def test_parser_forgets_data_without_a_header():
    parser = FrameParser()
    assert parser.feed(b"\x01\x02\x03") == []
    assert parser.feed(IDLE_FRAME) == [IDLE_FRAME]


def test_control_commands_match_what_the_app_and_the_pad_use():
    from custom_components.kingsmith.protocol import set_speed, toggle_belt, wake

    assert wake().hex() == "f7a20201a5fd"  # set mode manual, woke a pad from standby
    assert toggle_belt().hex() == "f7a20401a7fd"  # started and stopped the belt
    assert set_speed(2.0).hex() == "f7a20114b7fd"  # as in the capture
    assert set_speed(2.4).hex() == "f7a20118bbfd"


def test_speed_is_limited():
    import pytest

    from custom_components.kingsmith.protocol import MAX_SPEED_KMH, MIN_SPEED_KMH, set_speed

    assert set_speed(MIN_SPEED_KMH) and set_speed(MAX_SPEED_KMH)
    for bad in (0, 0.9, 12.1, 13, -1):
        with pytest.raises(ValueError):
            set_speed(bad)
