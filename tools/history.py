#!/usr/bin/env python3
"""Sync the clock the way the app does (A5), then ask for the stored session records (A7) and print them.

A5 sets the pad's clock to the phone/computer's local time. The first four payload bytes are the local time in
seconds, as in the capture. The last two (EF 1A) are copied from the capture because their meaning is not known.
It does not move the belt.

    python3 tools/history.py [address]
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import time
from datetime import datetime
from pathlib import Path

from bleak import BleakClient, BleakScanner

PROTOCOL = Path(__file__).resolve().parents[1] / "custom_components" / "kingsmith" / "protocol.py"
spec = importlib.util.spec_from_file_location("kingsmith_protocol", PROTOCOL)
protocol = importlib.util.module_from_spec(spec)
spec.loader.exec_module(protocol)

SERVICE_UUID = "0000fe00-0000-1000-8000-00805f9b34fb"
NOTIFY_UUID = "0000fe01-0000-1000-8000-00805f9b34fb"
WRITE_UUID = "0000fe02-0000-1000-8000-00805f9b34fb"

QUERY_PARAMS = protocol.build(0xA6, b"\x00\x00\x00\x00")
QUERY_HISTORY = bytes.fromhex("f7a7aaff50fd")


def time_sync() -> bytes:
    local = datetime.now().astimezone()
    seconds = int(time.time()) + int(local.utcoffset().total_seconds())
    return protocol.build(0xA5, seconds.to_bytes(4, "big") + bytes.fromhex("ef1a"))


async def main() -> None:
    target = sys.argv[1].upper() if len(sys.argv) > 1 else None
    found = await BleakScanner.find_device_by_filter(
        lambda d, ad: (d.address.upper() == target) if target else SERVICE_UUID in [u.lower() for u in ad.service_uuids],
        timeout=30,
    )
    if found is None:
        sys.exit("no pad found")

    parser = protocol.FrameParser()
    start = time.time()

    def on_notify(_, data: bytearray) -> None:
        print(f"{time.time() - start:6.1f}s RAW   {bytes(data).hex(' ')}", flush=True)
        for frame in parser.feed(bytes(data)):
            print(f"{time.time() - start:6.1f}s FRAME {frame.hex(' ')}", flush=True)

    async with BleakClient(found) as client:
        await client.start_notify(NOTIFY_UUID, on_notify)

        async def send(label: str, frame: bytes, wait: float = 2.0) -> None:
            print(f"\n>>> {label}: {frame.hex(' ')}", flush=True)
            await client.write_gatt_char(WRITE_UUID, frame, response=False)
            await asyncio.sleep(wait)

        await send("status", protocol.request_status())
        await send("A5 time sync (local time)", time_sync(), 3)
        await send("status", protocol.request_status())
        await send("A6 parameters", QUERY_PARAMS, 3)
        await send("A7 history (255 records max)", QUERY_HISTORY, 8)
        await send("status", protocol.request_status())


if __name__ == "__main__":
    asyncio.run(main())
