#!/usr/bin/env python3
"""Print everything a WalkingPad tells us: GATT table, Device Information, every raw
notification and the decoded frames.

By default it sends only queries the vendor app also sends on connect: status (A2, every 2 s),
parameters (A6) and last stats (A7). It never sends the unexplained A5/B1 writes, so the belt cannot
move.

    python3 tools/dump.py [seconds] [address]
    python3 tools/dump.py [seconds] [address] --start     # START THE BELT, see below

``--start`` sends the one command that moves the belt (F7 A2 04 01 A7 FD, as captured from the app)
after a 5 second countdown. Only use it while standing on the belt with a hand on the stop button:
the pad stops by itself after about ten seconds if nobody is on it. Nothing else that moves the belt
(speed, stop) is ever sent; stop it with the pad itself, or step off.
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

QUERY_PARAMS = protocol.build(0xA6, b"\x00\x00\x00\x00")  # F7 A6 00 00 00 00 A6 FD
QUERY_LAST = bytes.fromhex("f7a7aaff50fd")
START_BELT = bytes.fromhex("f7a20401a7fd")
START_COUNTDOWN = 5


def describe(frame: bytes) -> str:
    status = protocol.decode_status(frame)
    if status:
        return (
            f"STATUS state={status.state}({status.state_name}) speed={status.speed:.1f}km/h "
            f"mode={status.mode} time={status.seconds}s dist_raw={status.distance_raw} "
            f"steps={status.steps} byte14={status.unknown_14}"
        )
    cmd, payload = frame[1], frame[2:-2]
    if cmd == 0xB2 and payload[:2] == b"\x02\x0c":
        return f"EVENT speed -> {payload[2] / 10:.1f} km/h"
    if cmd == 0xB2 and payload[:2] == b"\x03\x0d":
        return f"EVENT session clock {int.from_bytes(payload[2:], 'big')}s"
    return f"cmd=0x{cmd:02X} payload={payload.hex(' ')}"


async def main() -> None:
    start_belt = "--start" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--start"]
    seconds = int(args[0]) if args else 60
    target = args[1].upper() if len(args) > 1 else None

    print("scanning...", flush=True)
    found = await BleakScanner.find_device_by_filter(
        lambda d, ad: (d.address.upper() == target) if target else SERVICE_UUID in [u.lower() for u in ad.service_uuids],
        timeout=30,
    )
    if found is None:
        sys.exit("no pad found (is it awake, close to the Mac, and KS Fit closed?)")

    parser = protocol.FrameParser()
    start = time.time()

    def on_notify(_, data: bytearray) -> None:
        t = time.time() - start
        print(f"{t:7.1f}s RAW  {bytes(data).hex(' ')}", flush=True)
        for frame in parser.feed(bytes(data)):
            print(f"{t:7.1f}s      {describe(frame)}", flush=True)

    async with BleakClient(found) as client:
        print(f"connected to {found.address} name={found.name!r} mtu={client.mtu_size}")
        print("\n== GATT ==")
        for svc in client.services:
            print(f"service {svc.uuid}")
            for ch in svc.characteristics:
                line = f"    {ch.uuid} handle=0x{ch.handle:04x} {','.join(ch.properties)}"
                if "read" in ch.properties:
                    try:
                        value = bytes(await client.read_gatt_char(ch))
                        line += f"  = {value!r} ({value.hex(' ')})"
                    except Exception as err:  # noqa: BLE001
                        line += f"  = read failed: {err}"
                print(line)

        print("\n== LIVE (step on the belt / use the app's pad controls to see changes) ==", flush=True)
        await client.start_notify(NOTIFY_UUID, on_notify)
        await client.write_gatt_char(WRITE_UUID, QUERY_PARAMS, response=False)
        await asyncio.sleep(0.5)
        await client.write_gatt_char(WRITE_UUID, QUERY_LAST, response=False)
        end = time.time() + seconds
        start_at = time.time() + START_COUNTDOWN if start_belt else None
        if start_belt:
            print(f"!! --start: the belt will START in {START_COUNTDOWN} s. Be on it. Ctrl+C to abort.", flush=True)
        while time.time() < end:
            if start_at is not None and time.time() >= start_at:
                print(f"{time.time() - start:7.1f}s >>> SENDING START {START_BELT.hex(' ')}", flush=True)
                await client.write_gatt_char(WRITE_UUID, START_BELT, response=False)
                start_at = None
            await client.write_gatt_char(WRITE_UUID, protocol.request_status(), response=False)
            await asyncio.sleep(2)
        print("\ndone")


if __name__ == "__main__":
    asyncio.run(main())
