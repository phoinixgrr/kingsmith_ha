#!/usr/bin/env python3
"""Try to wake a WalkingPad from standby by switching it to manual mode.

Reads the status first and only sends the mode switch (F7 A2 02 01 A5 FD) if the pad reports standby
(mode 2). The command changes the mode only, it does not start the belt. Prints the status before and
after so you can see whether the pad woke up.

    python3 tools/wake.py [address]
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

MODE_MANUAL = 1
MODE_STANDBY = 2
SWITCH_TO_MANUAL = protocol.build(0xA2, bytes([0x02, MODE_MANUAL]))  # F7 A2 02 01 A5 FD


async def main() -> None:
    target = sys.argv[1].upper() if len(sys.argv) > 1 else None
    print("scanning...", flush=True)
    found = await BleakScanner.find_device_by_filter(
        lambda d, ad: (d.address.upper() == target) if target else SERVICE_UUID in [u.lower() for u in ad.service_uuids],
        timeout=30,
    )
    if found is None:
        sys.exit("no pad found (is it close to the Mac, and KS Fit closed?)")

    latest: dict[str, object] = {}
    parser = protocol.FrameParser()
    start = time.time()

    def on_notify(_, data: bytearray) -> None:
        for frame in parser.feed(bytes(data)):
            if (status := protocol.decode_status(frame)) is not None:
                latest["status"] = status
                print(f"{time.time() - start:6.1f}s  state={status.state}({status.state_name}) mode={status.mode} speed={status.speed}", flush=True)
            else:
                print(f"{time.time() - start:6.1f}s  other frame {frame.hex(' ')}", flush=True)

    async with BleakClient(found) as client:
        print(f"connected to {found.address}", flush=True)
        await client.start_notify(NOTIFY_UUID, on_notify)
        for _ in range(3):
            await client.write_gatt_char(WRITE_UUID, protocol.request_status(), response=False)
            await asyncio.sleep(1.5)

        status = latest.get("status")
        if status is None:
            sys.exit("no status reply, giving up")
        if status.mode != MODE_STANDBY:
            print(f"pad is already awake (mode {status.mode}), nothing to do")
            return

        print(f">>> pad is in standby, sending mode switch {SWITCH_TO_MANUAL.hex(' ')}", flush=True)
        await client.write_gatt_char(WRITE_UUID, SWITCH_TO_MANUAL, response=False)
        for _ in range(5):
            await asyncio.sleep(1.5)
            await client.write_gatt_char(WRITE_UUID, protocol.request_status(), response=False)
        await asyncio.sleep(1)
        after = latest["status"]
        print("RESULT:", "pad woke up" if after.mode == MODE_MANUAL else f"still mode {after.mode}, did not wake")


if __name__ == "__main__":
    asyncio.run(main())
