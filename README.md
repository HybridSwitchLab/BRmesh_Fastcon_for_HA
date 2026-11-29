# BRmesh (Broadlink Fastcon) for Home Assistant

Control BRmesh / Broadlink Fastcon Bluetooth lights **directly from the Bluetooth adapter of your Home Assistant host**: no ESP32, no cloud, no gateway.

*Deutsch: siehe [unten](#deutsch).*

> **Status: early / beta.** Tested with one installation (12 RGB+white spots, Home Assistant OS 18, Intel laptop adapter). Feedback welcome.

## Features

- One light entity per bulb: on/off, brightness, RGB, white
- **Fastcon groups**: one broadcast switches all bulbs of a room at the same moment, plus an "all lights" entity (group 0)
- Config flow: mesh key + light list in the UI, options for groups and send duration
- No extra Python requirements; talks to BlueZ over D-Bus (`dbus-fast`, already part of Home Assistant)
- Assumed state (the bulbs send no feedback), restored after a restart

## Requirements

- A Linux host where Home Assistant uses **BlueZ** (Home Assistant OS, Supervised, Container with D-Bus access) and a local Bluetooth adapter within range of the bulbs
- ESPHome Bluetooth proxies **cannot** be used: they don't send arbitrary advertisements. For that setup use [esphome-fastcon](https://github.com/dennispg/esphome-fastcon) on an ESP32.
- Bulbs paired with the **BRmesh** app (Android `com.brgd.brblmesh` / iOS). The *brLight* app uses a different protocol.

## Installation

Marketplace / HACS: add this repository as a custom repository (category *Integration*), install **BRmesh (Broadlink Fastcon)**, restart Home Assistant.

Manual: copy `custom_components/brmesh` into your `config/custom_components/` and restart.

## Setup

1. **Settings → Devices & services → Add integration → BRmesh**
2. **Mesh key**: 8 hex characters, see [Finding the mesh key](#finding-the-mesh-key) below.
3. **Lights**: one per line, `address: name`, e.g. `1: Kitchen 1`. Addresses are usually 1, 2, 3 … in the order the bulbs were added in the app.
4. Optional, under **Configure**: groups (`number: name = addresses`, numbers 1-192), e.g. `1: Living room = 8, 9, 10`. Then run the action **`brmesh.assign_groups`** once to write the group numbers into the bulbs. This overwrites groups set up in the BRmesh app.

## Finding the mesh key

The BRmesh app creates one key per installation. Three ways to get it:

1. **Sniff one app command (easiest, Android and iOS).** Run the sniffer from [tools/](tools/README.md) on any PC with Bluetooth, switch a light a few times in the BRmesh app close to the PC, then run `decode_sniff.py` without a key. Every Fastcon command is zero-padded, and the padding is only XORed with the mesh key, so the key can be read straight from the packet:
   ```
   python tools/sniff_all.py 120 -80 > capture.txt
   python tools/decode_sniff.py capture.txt
   ...
   mesh key: 1a2b3c4d  (12 of 13 packets agree)
   ```
2. **Android + adb:** read it from `adb logcat` while toggling a light, see [esphome-fastcon](https://github.com/dennispg/esphome-fastcon#finding-your-mesh-key).
3. **App backup (how we found it first):** the BRmesh app's backup file contains the key as `Ctrlkey`. Don't confuse it with the per-device `key` field: that is the default pairing key `5e367bc4` and won't control paired bulbs. The backup is encrypted by the app; this project does not ship a decryptor. Sniffing is simpler anyway.

## How it works

BRmesh bulbs listen for BLE advertisements whose manufacturer data carries a whitened, encrypted Fastcon packet. The bulbs only accept it when the advertisement starts with a Flags AD, which stock BlueZ puts at the end. This integration registers a *peripheral* advertisement while the adapter is briefly discoverable, so the **kernel** inserts the Flags AD first, without patching BlueZ. Details: [docs/protocol-en.md](docs/protocol-en.md) (English summary) and [docs/protocol.md](docs/protocol.md) (full German version with source references and test vectors).

The adapter is discoverable while commands are being sent and for 3 seconds afterwards.

## Troubleshooting

| Symptom | Check |
|---|---|
| No bulb reacts | Is the mesh key the backup's `Ctrlkey`? Does the BRmesh app still control the bulbs (re-pairing creates a new key)? Is the HA host's adapter within range (closed laptop lids and metal racks cost a lot)? |
| Some commands are missed | Raise **Send duration** under *Configure* (default 500 ms, 100 ms works in the reference setup). |
| A room group doesn't react, single bulbs do | Run `brmesh.assign_groups` again. The BRmesh app may have written its own group number into the bulbs. Try *BRmesh Alle* (group 0) first: if that works, group commands themselves are fine. |
| State in HA is wrong | The bulbs send no feedback; changes made in the BRmesh app or by cutting power are not seen by HA. |
| Is anything sent at all? | *Settings → Devices & services → BRmesh → Enable debug logging*. Each command is logged (`on air after … ms`) and also appended to `config/brmesh_timing.log` while debug logging is on. To see the packets over the air, use the sniffer in [tools/](tools/README.md). |

## Credits

The protocol code is ported from [dennispg/esphome-fastcon](https://github.com/dennispg/esphome-fastcon) (MIT, © 2025 Dennis George). Thanks also to [Mooody](https://mooody.me/posts/2023-04/reverse-the-fastcon-ble-protocol/) for the original reverse engineering, [ArcadeMachinist/brMeshMQTT](https://github.com/ArcadeMachinist/brMeshMQTT) and [KDragon75/fastcon](https://github.com/KDragon75/fastcon) for their notes and app-log test vectors, and the [Home Assistant community thread](https://community.home-assistant.io/t/brmesh-app-bluetooth-lights/473486).

Not affiliated with Broadlink or the BRmesh app. Names are used only to describe compatibility.

## License

MIT, see [LICENSE](LICENSE). `fastcon.py` contains code ported from esphome-fastcon, see [LICENSES/esphome-fastcon-MIT.txt](LICENSES/esphome-fastcon-MIT.txt).

---

## Deutsch

Steuert BRmesh-/Broadlink-Fastcon-Bluetooth-Lampen **direkt über den Bluetooth-Adapter des Home-Assistant-Rechners**, ohne ESP32, ohne Cloud und ohne Gateway.

**Funktionen:** eine Licht-Entität pro Lampe (an/aus, Helligkeit, RGB, Weiß), **Fastcon-Gruppen** (ein Paket schaltet alle Lampen eines Raums gleichzeitig) und eine Entität für alle Lampen, Einrichtung über die Oberfläche, keine zusätzlichen Abhängigkeiten.

**Voraussetzungen:** Home Assistant mit BlueZ (z. B. Home Assistant OS) und ein eigener Bluetooth-Adapter in Reichweite der Lampen. ESPHome-Bluetooth-Proxys funktionieren nicht, dafür gibt es [esphome-fastcon](https://github.com/dennispg/esphome-fastcon).

**Einrichtung:**
1. **Einstellungen → Geräte & Dienste → Integration hinzufügen → BRmesh**
2. **Mesh-Key:** 8 Hex-Zeichen. Wir haben ihn zuerst aus einer BRmesh-Sicherung gelesen (Feld `Ctrlkey`, nicht das Feld `key` der einzelnen Lampen). **Einfacher ist das Mitlesen:** Lauscher aus [tools/](tools/README.md) am PC starten, in der App ein paar Mal eine Lampe schalten, dann `python tools/decode_sniff.py capture.txt` ohne Key aufrufen. Das Skript zeigt den Mesh-Key an. Das klappt mit Android und iOS, ohne Sicherung und ohne `adb`.
3. **Lampen:** eine pro Zeile als `Adresse: Name`, z. B. `1: Küche 1`
4. Optional unter **Konfigurieren**: Gruppen als `Nummer: Name = Adressen` (z. B. `3: Wohnzimmer = 8, 9, 10`). Die Maske schlägt Gruppen aus den Lampennamen vor. Danach einmalig die Aktion **`brmesh.assign_groups`** ausführen. Das überschreibt Gruppen aus der BRmesh-App.

Die Lampen melden ihren Zustand nicht zurück. HA zeigt den zuletzt gesendeten Zustand an.

**Fehlersuche:**
- **Keine Lampe reagiert:** Ist der Key der `Ctrlkey` aus der Sicherung? Steuert die BRmesh-App die Lampen noch? Ist der Adapter in Reichweite?
- **Befehle gehen verloren:** unter *Konfigurieren* die Sendedauer erhöhen.
- **Eine Raumgruppe reagiert nicht:** `brmesh.assign_groups` erneut ausführen. Zuerst *BRmesh Alle* testen.
- **Wird überhaupt gesendet?** Debug-Protokollierung der Integration einschalten (`config/brmesh_timing.log`) oder mit den Werkzeugen in [tools/](tools/README.md) mitlesen.

Das Protokoll ist ausführlich in [docs/protocol.md](docs/protocol.md) beschrieben (englische Kurzfassung: [docs/protocol-en.md](docs/protocol-en.md)).
