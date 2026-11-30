#!/usr/bin/env python3
"""Start the belt, let it run a few seconds, then send the same command again to see if it stops.

THIS MOVES THE BELT. Only run it while standing on the belt with a hand on the stop button. The app has a
single ``startOrStop`` command (F7 A2 04 01 A7 FD); this tests whether it toggles.

Sequence: wake the pad if it is in standby, send the command (start), wait for ``running`` and hold for a few
seconds, send the command once more (stop), and report what the pad did. The command is never sent a third
time, so a failed stop cannot turn into another start.

    python3 tools/cycle.py [run_seconds] [address]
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

WAKE = protocol.build(0xA2, b"\x02\x01")  # F7 A2 02 01 A5 FD
START_STOP = protocol.build(0xA2, b"\x04\x01")  # F7 A2 04 01 A7 FD


async def main() -> None:
    run_seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    target = sys.argv[2].upper() if len(sys.argv) > 2 else None

    print("scanning...", flush=True)
    found = await BleakScanner.find_device_by_filter(
        lambda d, ad: (d.address.upper() == target) if target else SERVICE_UUID in [u.lower() for u in ad.service_uuids],
        timeout=30,
    )
    if found is None:
        sys.exit("no pad found")

    latest: dict[str, object] = {}
    parser = protocol.FrameParser()
    start = time.time()

    def now() -> str:
        return f"{time.time() - start:6.1f}s"

    def on_notify(_, data: bytearray) -> None:
        for frame in parser.feed(bytes(data)):
            if (status := protocol.decode_status(frame)) is not None:
                latest["status"] = status
                print(f"{now()}  state={status.state}({status.state_name}) mode={status.mode} speed={status.speed} time={status.seconds}s", flush=True)
            elif frame[1] == 0xB2 and frame[2:4] == b"\x02\x0c":
                print(f"{now()}  event speed -> {frame[4] / 10} km/h", flush=True)
            else:
                print(f"{now()}  other {frame.hex(' ')}", flush=True)

    async def write(frame: bytes, label: str) -> None:
        print(f"{now()} >>> {label}: {frame.hex(' ')}", flush=True)
        await client.write_gatt_char(WRITE_UUID, frame, response=False)

    async def wait_for(predicate, timeout: float) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            await client.write_gatt_char(WRITE_UUID, protocol.request_status(), response=False)
            await asyncio.sleep(0.7)
            if (s := latest.get("status")) is not None and predicate(s):
                return True
        return False

    async with BleakClient(found) as client:
        print(f"connected to {found.address}", flush=True)
        await client.start_notify(NOTIFY_UUID, on_notify)
        if not await wait_for(lambda s: True, 6):
            sys.exit("no status reply")

        if latest["status"].mode == 2:
            await write(WAKE, "wake (mode manual)")
            if not await wait_for(lambda s: s.mode == 1, 8):
                sys.exit("pad did not wake, not starting")

        print("!! starting in 3 s, be on the belt", flush=True)
        await asyncio.sleep(3)
        await write(START_STOP, "START")
        if not await wait_for(lambda s: s.state == protocol.STATE_RUNNING, 15):
            print("RESULT: the belt did not reach running, nothing more sent")
            return

        print(f"{now()} running, holding {run_seconds} s", flush=True)
        end = time.time() + run_seconds
        while time.time() < end:
            await client.write_gatt_char(WRITE_UUID, protocol.request_status(), response=False)
            await asyncio.sleep(0.7)

        await write(START_STOP, "STOP (same command again)")
        stopped = await wait_for(lambda s: s.state != protocol.STATE_RUNNING and s.speed == 0.0, 12)
        print("RESULT:", "the same command STOPPED the belt (toggle confirmed)" if stopped
              else "belt still running after 12 s. NOT resending. Stop it with the pad or step off.")


if __name__ == "__main__":
    asyncio.run(main())
