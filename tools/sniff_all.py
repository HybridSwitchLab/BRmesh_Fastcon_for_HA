"""Log every strong BLE advertisement (any format) to find how the BRmesh app sends.

Usage: py -3.13 tools/sniff_all.py [seconds] [min_rssi]
"""

import asyncio
import sys
import time

from bleak import BleakScanner


async def main(seconds: float, min_rssi: int) -> None:
    seen: dict[str, int] = {}

    def cb(device, adv) -> None:
        if adv.rssi < min_rssi:
            return
        parts = [f"m{cid:04x}={d.hex()}" for cid, d in adv.manufacturer_data.items()]
        parts += [f"s{u[4:8]}={d.hex()}" for u, d in adv.service_data.items()]
        parts += [f"u{u[4:8]}" for u in adv.service_uuids]
        try:
            raw = getattr(adv.platform_data[1], "adv", None)
            parts.append(f"type={raw.advertisement_type} flags={raw.advertisement.flags}")
        except Exception:  # noqa: BLE001
            pass
        key = " ".join(parts) or "(empty)"
        seen[key] = seen.get(key, 0) + 1
        if seen[key] == 1:
            print(f"{time.strftime('%H:%M:%S')} {device.address} rssi={adv.rssi} {key}", flush=True)

    async with BleakScanner(cb, scanning_mode="active"):
        print(f"listening {seconds:.0f}s, rssi >= {min_rssi} ...", flush=True)
        await asyncio.sleep(seconds)
    print(f"done, {len(seen)} distinct", flush=True)


if __name__ == "__main__":
    a = sys.argv
    asyncio.run(main(float(a[1]) if len(a) > 1 else 120, int(a[2]) if len(a) > 2 else -70))
