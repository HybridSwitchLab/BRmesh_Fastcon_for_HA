# Broadlink Fastcon (BRmesh): protocol summary

English summary of [protocol.md](protocol.md) (German), which has the byte-level details, references to the source files of [esphome-fastcon](https://github.com/dennispg/esphome-fastcon), BlueZ and the Linux kernel, and test vectors.

## Packet pipeline

```
light data (1 or 6 bytes)
  -> inner payload (12 bytes)
    -> body (16 bytes): header, sequence, safe key, checksum, XOR with keys
      -> RF packet (24 bytes): sync 71 0F 55, address C1 C2 C3, body, CRC16
        -> BLE data whitening for channel 37, pre-advanced to the packet's position
          -> manufacturer data, company ID 0xFFF0 (F0 FF on air)
```

The bulbs don't use a BLE stack. They receive the raw 2.4 GHz bit stream and sync on their own pattern. Because the BLE controller whitens everything it sends, the packet is pre-whitened with the same LFSR, so that on channel 37 the raw Fastcon packet is what is actually on air.

## Commands seen from the BRmesh app

| Action | Inner payload |
|---|---|
| on / off | `22 <light> 80` / `22 <light> 00` |
| brightness (1-127), no on bit | `22 <light> <b>` |
| colour | `72 <light> <80\|b> <blue> <red> <green> 00 00` |
| white | `72 <light> <80\|b> 00 00 00 7f 7f` |
| group on / off | `43 2a a8 <group> 80` / `... 00` (group 0 = all, 253-255 = app temporary groups) |
| write a group number into a bulb | `21 <light> <group>`, forward bit clear (from esphome-fastcon) |
| time sync (probably) | `89 00 <yy> <mm> <dd> <weekday> <hh> <mm>` |

The colour byte order is **blue, red, green**. The mesh key is the backup's `Ctrlkey`. The per-device `key` field is the default pairing key `5e367bc4`.

## The key finding: Flags must come first

The whitening only lines up if the packet sits at the position it was computed for, and the bulbs only accept packets with a **Flags AD in front**:

| Sender | AD layout | Position | Bulbs react |
|---|---|---|---|
| Android app, ESP32 | `02 01 xx` + `1B FF F0 FF <24>` | 15 | yes |
| iOS app (no manufacturer data allowed) | `02 01 xx` + 13 × 16-bit UUIDs | 13 | yes |
| BlueZ `broadcast` | `1B FF F0 FF <24>` (no Flags) | 12 | **no** |
| BlueZ `peripheral` + `Discoverable` property | manufacturer data, Flags **at the end** | 12 | **no** |
| **BlueZ `peripheral`, adapter discoverable** | kernel puts Flags **first** | 15 | **yes** |

Stock BlueZ serialises its own Flags AD after all other data (`src/shared/ad.c`, `bt_ad_generate`). That's why earlier attempts needed a patched BlueZ. But when a *peripheral* advertisement carries no Flags of its own and the adapter is discoverable, BlueZ asks the kernel to add them (`MGMT_ADV_FLAG_DISCOV`), and the kernel writes them **before** the advertising data (`net/bluetooth/eir.c`, `eir_create_adv_data`). This integration uses exactly that. It keeps the adapter discoverable while commands are queued and for 3 seconds afterwards.

## Timing (reference setup)

- registering an advertisement with BlueZ: 6-9 ms
- switching the adapter to discoverable: ~200 ms (only for the first command of a burst)
- send duration 100 ms per command is reliable. A group command reaches all members at once.
