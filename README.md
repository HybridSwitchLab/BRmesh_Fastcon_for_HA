# BRmesh (Broadlink Fastcon) for Home Assistant

Control BRmesh / Broadlink Fastcon Bluetooth lights **directly from the Bluetooth adapter of your Home Assistant host**: no ESP32, no cloud, no gateway.

> **Status: early / beta.** Tested with one installation (12 RGB+white spots, Home Assistant OS 18, Intel laptop adapter). Feedback welcome.

## Features

- One light entity per bulb: on/off, brightness, RGB, white
- Optional colour temperature (warm/cold white) for bulbs with separate warm and cold white LEDs (contributed, not tested by the maintainer)
- **Fastcon groups**: one broadcast switches all bulbs of a room at the same moment, plus an "all lights" entity (group 0)
- Config flow: mesh key + light list in the UI, options for groups, colour temperature and send duration
- No extra Python requirements; talks to BlueZ over D-Bus (`dbus-fast`, already part of Home Assistant)
- Assumed state (the bulbs send no feedback), restored after a restart

## Requirements

- A Linux host where Home Assistant uses **BlueZ** (Home Assistant OS, Supervised, Container with D-Bus access) and a local Bluetooth adapter within range of the bulbs
- ESPHome Bluetooth proxies **cannot** be used: they don't send arbitrary advertisements. For that setup use [esphome-fastcon](https://github.com/dennispg/esphome-fastcon) on an ESP32.
- Bulbs paired with the **BRmesh** app (Android `com.brgd.brblmesh` / iOS). The *brLight* app uses a different protocol.

## Installation

Not listed in the store yet, so searching won't find it. Install it via link or by hand:

- **Via link:** in the Marketplace use *Add from link* (HACS: *Custom repositories*) with `https://github.com/HybridSwitchLab/BRmesh_Fastcon_for_HA`, type *Integration*. Install **BRmesh (Broadlink Fastcon)** and restart Home Assistant.
- **By hand:** copy `custom_components/brmesh` into your `config/custom_components/` and restart.

## Setup

1. **Settings → Devices & services → Add integration → BRmesh**
2. Choose **Detect automatically**. Open the BRmesh app near the HA Bluetooth adapter (or a Bluetooth proxy) and **switch each light on and off once**. Press *Submit* to refresh: the dialog shows the packets heard, whether the mesh key was found (✓) and the light addresses.
3. Continue: mesh key and lights are pre-filled. **Give your lights names** (the app doesn't send them, only addresses), e.g. `1: Kitchen 1`.

Prefer to type it in? Choose **Enter manually** and see [Finding the mesh key](#finding-the-mesh-key).
4. Optional, under **Configure**: groups (`number: name = addresses`, numbers 1-192), e.g. `1: Living room = 8, 9, 10`. The suggestion is pre-filled from your light names. On save, the group numbers are **written into the bulbs automatically** (only for bulbs whose group changed). This overwrites groups set up in the BRmesh app.
5. Optional: **Color temperature (warm/cold white)** replaces the single white mode with a warm/cold slider. Only for bulbs with separate warm and cold white LEDs; RGB bulbs with one white LED don't react to the white tones. Contributed by Marco Carvalho and tested on his warm/cold bulbs, **not tested by the maintainer** (our bulbs have only one white LED).

## Finding the mesh key

The BRmesh app creates one key (8 hex characters) per installation. **Normally you don't need this section:** *Detect automatically* in the config flow finds the key and the lights by itself. The ways below are for manual setup or for other projects such as esphome-fastcon.

### Option A: listen to what the BRmesh app sends (recommended, Android and iOS)

You need a PC (Windows, Linux or macOS) with Bluetooth, close to your phone.

1. Install [Python 3.10+](https://www.python.org/downloads/). On Windows tick *"Add python.exe to PATH"*.
2. Download this repository (*Code → Download ZIP*), unzip it and open a terminal in that folder.
3. Install the Bluetooth library:
   ```
   pip install bleak
   ```
4. Start listening for 2 minutes:
   ```
   python tools/sniff_all.py 120 -80 > capture.txt
   ```
   `120` = seconds, `-80` = minimum signal strength in dBm (filters out distant devices; use `-90` if nothing shows up).
5. While it runs, **switch one light on and off 3-4 times** in the BRmesh app, with the phone next to the PC.
6. Read the key:
   ```
   python tools/decode_sniff.py capture.txt
   ```
   The last line shows it, e.g. `mesh key: 1a2b3c4d  (12 of 13 packets agree)`.

**Bonus: the light addresses.** Repeat steps 4-5 and switch each light once, in a known order. Then run `python tools/decode_sniff.py capture.txt <key>`. In the `inner=22XX…` / `inner=72XX…` column, `XX` is the light's address in hex (`0a` = 10).

### Option B: from the BRmesh app backup

This is how we found the key first.

1. Create a backup in the BRmesh app and copy the file (`BRMESH_BACKUP<date>.json`) to your PC.
2. The file is **not plain JSON**: it is Base64-encoded and AES-encrypted with a key built into the app. We found that key by analysing the app and decrypted our own backup with it. We deliberately **don't publish the app's key or a decryptor**: it is the vendor's, and it would open every user's backup. How to find the app's key yourself and decrypt the file is described step by step in [docs/protocol-en.md](docs/protocol-en.md#reading-the-mesh-key-from-the-app-backup-how-we-did-it), including a short Python snippet. If that's too technical, use Option A, which gives you the same key. Remember that the backup contains your mesh key.
3. In the decrypted text, the key is the field **`Ctrlkey`**. The `BleDv` list shows each light's `addr` (= address) and `name`.
   Don't confuse it with the per-device field `key`: that is the default pairing key `5e367bc4` and won't control paired bulbs.

### Option C: Android with adb

Read it from `adb logcat` while toggling a light, see [esphome-fastcon](https://github.com/dennispg/esphome-fastcon#finding-your-mesh-key). Needs developer options and USB debugging on the phone.

## How it works

BRmesh bulbs listen for BLE advertisements whose manufacturer data carries a whitened, encrypted Fastcon packet. The bulbs only accept it when the advertisement starts with a Flags AD, which stock BlueZ puts at the end. This integration registers a *peripheral* advertisement while the adapter is briefly discoverable, so the **kernel** inserts the Flags AD first, without patching BlueZ. Details: [docs/protocol-en.md](docs/protocol-en.md) (English summary) and [docs/protocol.md](docs/protocol.md) (full German version with source references and test vectors).

The adapter is discoverable while commands are being sent and for 3 seconds afterwards.

## Roadmap

- ~~Automatic setup without a PC~~ done in 0.3.0: *Detect automatically* in the config flow.
- Optional state sync: follow commands sent from the BRmesh app, so HA notices when you switch lights there.
- Listing in the default store.

## Troubleshooting

| Symptom | Check |
|---|---|
| No bulb reacts | Is the mesh key the backup's `Ctrlkey`? Does the BRmesh app still control the bulbs (re-pairing creates a new key)? Is the HA host's adapter within range (closed laptop lids and metal racks cost a lot)? |
| Some commands are missed | Raise **Send duration** under *Configure* (default 500 ms, 100 ms works in the reference setup). |
| A room group doesn't react, single bulbs do | Run the action `brmesh.assign_groups` (rewrites all group numbers). The BRmesh app may have written its own group number into the bulbs, or a bulb missed the assignment. Try *BRmesh Alle* (group 0) first: if that works, group commands themselves are fine. |
| State in HA is wrong | The bulbs send no feedback; changes made in the BRmesh app or by cutting power are not seen by HA. |
| Is anything sent at all? | *Settings → Devices & services → BRmesh → Enable debug logging*. Each command is logged (`on air after … ms`) and also appended to `config/brmesh_timing.log` while debug logging is on. To see the packets over the air, use the sniffer in [tools/](tools/README.md). |

## Credits

The protocol code is ported from [dennispg/esphome-fastcon](https://github.com/dennispg/esphome-fastcon) (MIT, © 2025 Dennis George). Thanks also to [Mooody](https://mooody.me/posts/2023-04/reverse-the-fastcon-ble-protocol/) for the original reverse engineering, [ArcadeMachinist/brMeshMQTT](https://github.com/ArcadeMachinist/brMeshMQTT) and [KDragon75/fastcon](https://github.com/KDragon75/fastcon) for their notes and app-log test vectors, and the [Home Assistant community thread](https://community.home-assistant.io/t/brmesh-app-bluetooth-lights/473486).

Not affiliated with Broadlink or the BRmesh app. Names are used only to describe compatibility.

## License

MIT, see [LICENSE](LICENSE). `fastcon.py` contains code ported from esphome-fastcon, see [LICENSES/esphome-fastcon-MIT.txt](LICENSES/esphome-fastcon-MIT.txt).
