"""Listen for Fastcon advertisements (company id 0xFFF0) on Windows/Linux via bleak.

Usage: py -3.13 tools/sniff_fastcon.py [seconds]
Prints each distinct payload once, with RSSI and whether a Flags AD (type 0x01) was present.
"""

import asyncio
import sys
import time

from bleak import BleakScanner


def _flags_info(adv) -> str:
    try:  # Windows: platform_data = (sender, BluetoothLEAdvertisementReceivedEventArgs)
        raw = adv.platform_data[1]
        args = getattr(raw, "adv", raw)  # bleak RawAdvData(adv, scan)
        a = args.advertisement
        types = [s.data_type for s in a.data_sections]
        return f"flags={a.flags!r} sections={['%02x' % t for t in types]} type={args.advertisement_type}"
    except Exception as err:  # noqa: BLE001
        pd = getattr(adv, "platform_data", None)
        return f"flags=? ({err!r}; platform_data={[type(x).__name__ for x in pd] if pd else pd})"


async def main(seconds: float) -> None:
    seen: dict[bytes, int] = {}

    def cb(device, adv) -> None:
        data = adv.manufacturer_data.get(0xFFF0)
        if data is None:
            return
        seen[data] = seen.get(data, 0) + 1
        if seen[data] > 1:
            return
        print(
            f"{time.strftime('%H:%M:%S')} {device.address} rssi={adv.rssi} len={len(data)} "
            f"payload={data.hex()} {_flags_info(adv)}",
            flush=True,
        )

    async with BleakScanner(cb, scanning_mode="active"):
        print(f"listening {seconds:.0f}s ...", flush=True)
        await asyncio.sleep(seconds)
    print(f"done, {len(seen)} distinct payloads", flush=True)
    for data, n in seen.items():
        print(f"  {data.hex()} received {n}x", flush=True)


if __name__ == "__main__":
    asyncio.run(main(float(sys.argv[1]) if len(sys.argv) > 1 else 180))
