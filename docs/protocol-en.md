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
| color temperature (warm/cold white) | `72 <light> <80\|b> 00 00 00 <warm> <cold>` (`ff 00` = warm, `00 ff` = cold) |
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

## Reading the mesh key from the app backup (how we did it)

We don't publish the app's key, but the method is easy to reproduce with your own copy of the app:

1. Get the BRmesh APK (Android package `com.brgd.brblmesh`) and open it in a decompiler such as [jadx](https://github.com/skylot/jadx).
2. Search for the string `BRMESH_BACKUP` (the backup file name prefix) and the class `AESOperator`. It uses `AES/CBC/PKCS5Padding` with a **16-character key defined as a string constant** in that class. That constant is the key you need.
3. The backup file `BRMESH_BACKUP<yyyyMMddhhmmss>.json` is Base64 text, not JSON. Decode it and decrypt it with AES-128-CBC:
   ```python
   import base64
   from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

   APP_KEY = b"................"  # the 16-character constant from AESOperator

   data = base64.b64decode(open("BRMESH_BACKUP....json").read().strip())
   plain = Cipher(algorithms.AES(APP_KEY), modes.CBC(bytes(16))).decryptor().update(data)
   plain = plain[16:]            # we didn't recover the IV: only the first 16-byte block is garbled
   plain = plain[:-plain[-1]]    # strip PKCS#7 padding
   print(plain.decode("utf-8", "replace"))
   ```
   With CBC, a wrong IV only garbles the first block, and the fields you need come much later.
4. In the decrypted JSON, **`Ctrlkey`** is the mesh key. `BleDv[]` lists each light with `addr` (address), `name` and `groupId`. The per-device `key` field is the default pairing key `5e367bc4`, not the mesh key.

Sniffing (README, option A) gives the same mesh key without any of this.

## Timing (reference setup)

- registering an advertisement with BlueZ: 6-9 ms
- switching the adapter to discoverable: ~200 ms (only for the first command of a burst)
- send duration 100 ms per command is reliable. A group command reaches all members at once.
