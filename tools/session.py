#!/usr/bin/env python3
"""Run one walking session at a fixed speed, then read the stored session record (A7).

THIS MOVES THE BELT. Only run it while standing on the belt with a hand on the stop button.

Sequence: wake the pad if it is in standby, start the belt, set the speed once when the belt reports running,
let the session reach the requested duration, stop with the same toggle command once, then ask for the stored
record and print it next to the final live status. Nothing is ever sent twice, so a failed step cannot turn into
a second start.

    python3 tools/session.py [speed_kmh] [seconds] [address]
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import time
from pathlib import Path

from bleak import BleakClient, BleakScanner

PROTOCOL = Path(__file__).resolve().parents[1] / "custom_components" / "kingsmith" / "protocol.py"
spec = importlib.util.spec_from_file_location("kingsmith_protocol", PROTOCOL)
protocol = importlib.util.module_from_spec(spec)
spec.loader.exec_module(protocol)

SERVICE_UUID = "0000fe00-0000-1000-8000-00805f9b34fb"
NOTIFY_UUID = "0000fe01-0000-1000-8000-00805f9b34fb"
WRITE_UUID = "0000fe02-0000-1000-8000-00805f9b34fb"

WAKE = protocol.build(0xA2, b"\x02\x01")
START_STOP = protocol.build(0xA2, b"\x04\x01")


async def main() -> None:
    speed = float(sys.argv[1]) if len(sys.argv) > 1 else 2.0
    duration = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    target = sys.argv[3].upper() if len(sys.argv) > 3 else None
    if not 1.0 <= speed <= 6.0:
        sys.exit("speed must be between 1.0 and 6.0 km/h")
    set_speed = protocol.build(0xA2, bytes([0x01, round(speed * 10)]))

    found = await BleakScanner.find_device_by_filter(
        lambda d, ad: (d.address.upper() == target) if target else SERVICE_UUID in [u.lower() for u in ad.service_uuids],
        timeout=30,
    )
    if found is None:
        sys.exit("no pad found")

    latest: dict[str, object] = {}
    records: list[bytes] = []
    parser = protocol.FrameParser()
    start = time.time()
    now = lambda: f"{time.time() - start:6.1f}s"  # noqa: E731

    def on_notify(_, data: bytearray) -> None:
        for frame in parser.feed(bytes(data)):
            if (s := protocol.decode_status(frame)) is not None:
                latest["status"] = s
                print(f"{now()}  state={s.state}({s.state_name}) speed={s.speed} time={s.seconds}s dist={s.distance_raw} steps={s.steps}", flush=True)
            elif frame[1] == 0xA7:
                records.append(frame)
                print(f"{now()}  RECORD {frame.hex(' ')}", flush=True)
            elif frame[1] == 0xB2 and frame[2:4] == b"\x02\x0c":
                pass  # speed events, the status shows the same
            else:
                print(f"{now()}  other {frame.hex(' ')}", flush=True)

    async with BleakClient(found) as client:
        async def poll(seconds: float, until=None) -> bool:
            end = time.time() + seconds
            while time.time() < end:
                await client.write_gatt_char(WRITE_UUID, protocol.request_status(), response=False)
                await asyncio.sleep(0.8)
                if until is not None and (s := latest.get("status")) is not None and until(s):
                    return True
            return False

        async def write(label: str, frame: bytes) -> None:
            print(f"{now()} >>> {label}: {frame.hex(' ')}", flush=True)
            await client.write_gatt_char(WRITE_UUID, frame, response=False)

        await client.start_notify(NOTIFY_UUID, on_notify)
        if not await poll(6, lambda s: True):
            sys.exit("no status reply")
        if latest["status"].mode == 2:
            await write("wake", WAKE)
            if not await poll(8, lambda s: s.mode == 1):
                sys.exit("pad did not wake, not starting")

        print("!! starting in 3 s, be on the belt", flush=True)
        await asyncio.sleep(3)
        await write("START", START_STOP)
        if not await poll(15, lambda s: s.state == protocol.STATE_RUNNING):
            print("RESULT: belt did not reach running, nothing more sent")
            return

        await write(f"SET SPEED {speed}", set_speed)
        reached = await poll(duration + 20, lambda s: s.seconds >= duration)
        await write("STOP", START_STOP)
        await poll(12, lambda s: s.state != protocol.STATE_RUNNING and s.speed == 0.0)
        if not reached:
            print("note: session did not reach the requested duration before the stop")

        final = latest["status"]
        await asyncio.sleep(1)
        await write("A7 history", bytes.fromhex("f7a7aaff50fd")[:3] + b"\x01" + bytes([(0xA7 + 0xAA + 0x01) & 0xFF, 0xFD]))
        await poll(4)
        print("\n== SUMMARY ==")
        print(f"final status: time={final.seconds}s dist_raw={final.distance_raw} steps={final.steps} speed={final.speed}")
        if records:
            r = records[-1]
            print("record raw  :", r.hex(" "))
            print(f"record      : id={r[2:6].hex()} time={int.from_bytes(r[6:8], 'big')} dist={int.from_bytes(r[8:10], 'big')} "
                  f"steps={int.from_bytes(r[10:12], 'big')} x={int.from_bytes(r[12:14], 'big')} "
                  f"y={int.from_bytes(r[14:16], 'big')} z={int.from_bytes(r[16:18], 'big')}")
        else:
            print("no record received")


if __name__ == "__main__":
    asyncio.run(main())
