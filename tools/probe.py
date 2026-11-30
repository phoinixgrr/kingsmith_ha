#!/usr/bin/env python3
"""Read-only probe for a Kingsmith WalkingPad (advertises as KS-HC-BR2C / service FE00).

Connects, subscribes to FE01 and polls the status (F7 A2 ...) every 2 s. It never
sends a start, stop or speed command, so the belt cannot move.

    python3 tools/probe.py [seconds] [address]

Close KS Fit first: the pad accepts one connection at a time.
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


async def main() -> None:
    seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    target = sys.argv[2].upper() if len(sys.argv) > 2 else None

    print("scanning...")
    device = await BleakScanner.find_device_by_filter(
        lambda d, ad: (d.address.upper() == target)
        if target
        else SERVICE_UUID in [u.lower() for u in ad.service_uuids],
        timeout=30,
    )
    if device is None:
        sys.exit("no pad found (is it awake, close to the Mac, and KS Fit closed?)")

    parser = protocol.FrameParser()
    start = time.time()

    def on_notify(_, data: bytearray) -> None:
        for frame in parser.feed(bytes(data)):
            status = protocol.decode_status(frame)
            print(f"{time.time() - start:6.1f}s  {frame.hex(' ')}")
            if status:
                print(f"         {status}", flush=True)

    async with BleakClient(device) as client:
        print(f"connected to {device.address} ({device.name}), mtu {client.mtu_size}")
        for svc in client.services:
            print("service", svc.uuid)
            for ch in svc.characteristics:
                print("   ", ch.uuid, ch.properties)
        await client.start_notify(NOTIFY_UUID, on_notify)
        end = time.time() + seconds
        while time.time() < end:
            await client.write_gatt_char(WRITE_UUID, protocol.request_status(), response=False)
            await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(main())
