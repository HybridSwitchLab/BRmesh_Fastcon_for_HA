# Broadlink Fastcon (BRmesh): Paketformat

Dieses Dokument beschreibt Byte für Byte, wie ein Fastcon-Steuerbefehl entsteht, und dient als Grundlage für `custom_components/brmesh/fastcon.py`. Es enthält keine Schlüssel oder Gerätedaten der eigenen Installation.

## Quellen

| Kürzel | Repository | Commit | Lizenz |
|---|---|---|---|
| **EF** | [dennispg/esphome-fastcon](https://github.com/dennispg/esphome-fastcon) | `2ad7304` (05.11.2026) | MIT, © 2025 Dennis George |
| **BM** | [ArcadeMachinist/brMeshMQTT](https://github.com/ArcadeMachinist/brMeshMQTT) | `b7a669d` (13.12.2024) | keine Lizenzdatei → nur als Referenz, keinen Code übernehmen |
| **KD** | [KDragon75/fastcon](https://github.com/KDragon75/fastcon) | `8dc7103` (10.05.2026) | keine Lizenzangabe → nur als Referenz |
| **BZ** | [bluez/bluez](https://github.com/bluez/bluez) | `79162c1` (25.11.2026) | GPL/LGPL, nur gelesen |
| **LX** | [torvalds/linux](https://github.com/torvalds/linux) `net/bluetooth` | `7cd8495` (27.11.2026) | GPL-2.0, nur gelesen |

Die Quelle mit Vorrang ist **EF**. Pfadangaben wie `EF protocol.cpp:18` beziehen sich auf `components/fastcon/` im jeweiligen Commit.

---

## 1. Überblick

```
Lampendaten (1 oder 6 Byte)
   └─► Inner Payload (12 Byte)          single_control()     §3
         └─► Body (16 Byte, XOR)        generate_command()   §4
               └─► RF-Paket (24 Byte)   get_rf_payload()     §5
                     └─► Whitening      prepare_payload()    §6
                           └─► Manufacturer Data  F0 FF + 24 Byte   §7
```

Es gibt keine GATT-Verbindung und keine Rückmeldung der Lampen. Jeder Befehl ist ein einzelnes, nicht verbindbares BLE-Advertisement.

---

## 2. Lampendaten

Quelle: `EF fastcon_controller.cpp:220-302` (`get_light_data`). Die Bytewerte bestätigt KD in `FastCon_Protocol_Notes.md` §9–11.

**Kurzform, 1 Byte:** nur Ein/Aus und Helligkeit, die Lampe behält ihre letzte Farbe.

| Bit 7 | Bit 6–0 |
|---|---|
| 1 = an, 0 = aus | Helligkeit 1…127 |

- Aus: `0x00` (`EF fastcon_controller.cpp:232-235`)
- An: `0x80 | max(1, round(b * 127))` mit `b` ∈ [0, 1]. Es wird nie Helligkeit 0 mit gesetztem An-Bit gesendet (`:237-240`).

**Langform, 6 Byte:** Helligkeit und Farbe.

| Index | Inhalt |
|---|---|
| 0 | `0x80 \| Helligkeit` (wie oben) |
| 1 | **Blau** |
| 2 | **Rot** |
| 3 | **Grün** |
| 4 | Warmweiß |
| 5 | Kaltweiß |

Die Reihenfolge ist **B, R, G**, nicht RGB (`EF :267-272`, KD §10).

- **RGB:** Bytes 1–3 = Farbwert × 255, Bytes 4–5 = 0
- **Weiß-Modus (App-Mitschnitt):** `ff 00 00 00 7f 7f` bei voller Helligkeit, also Byte 4 = Byte 5 = `0x7f` und RGB = 0 (`EF :252-259`, KD §11)
- **Kalt-/Warmweiß:** Byte 4/5 = Warm/Kalt × 255 (`EF :274-278`)
- **Farbtemperatur:** Byte 4 = Warmweiß (`ff 00` = warm, z. B. 2700 K), Byte 5 = Kaltweiß (`00 ff` = kalt, z. B. 6500 K), laut Beitrag (PR #1) auf Warm-/Kaltweiß-Lampen bestätigt, von uns nicht getestet. Unsere Spots („RGB + Neutralweiß 5000 K“) reagieren auf `ff 00` und `00 ff` nicht, nur auf `7f 7f`. Hinweis: In `EF :280-299` ist die Mired-Interpolation (153…500) tatsächlich vertauscht (153 Mired ist kalt, sendet dort aber `ff 00`).

**Verhalten wie die App** (`EF fastcon_light.cpp:148-176`, README „Fastcon Light“): Ein- und Ausschalten mit unveränderter Helligkeit sendet nur die Kurzform. Eine Änderung der Helligkeit oder Farbe sendet die Langform, weil manche Lampen eine reine Helligkeitsänderung ignorieren. Ohne bekannte Farbe (z. B. direkt nach dem Start) wird nur die Kurzform gesendet, sonst würde die Lampe „schwarz“ leuchten (`EF fastcon_controller.cpp:261-264`).

---

## 3. Inner Payload, Einzellampe

Quelle: `EF fastcon_controller.cpp:304-316` (`single_control`), gleichlautend `BM mqtt2brMesh.py:338-358`.

12 Byte, rechts mit `0x00` aufgefüllt:

| Index | Wert |
|---|---|
| 0 | `((len(lampendaten) + 1) << 4) \| 2`, also **`0x22`** (Kurzform) oder **`0x72`** (Langform) |
| 1 | `light_id` (1–255) |
| 2… | Lampendaten (1 oder 6 Byte) |
| Rest | `0x00` |

Beispiele (KD §9/§10): `22 01 80 …` = Lampe 1 an, `72 01 E5 00 FF 00 …` = Lampe 1 rot.

### Weitere Inner Payloads (Befehlstyp ebenfalls 5)

Quelle: `EF fastcon_controller.cpp:376-448`, README „Protocol notes“.

| Befehl | Inner Payload | Forward-Bit |
|---|---|---|
| Gruppe steuern | `((len+3)<<4)\|3`, `2A A8` (Gerätetyp Licht, LE), `group_id`, Lampendaten | 1 |
| Eingebauter Effekt | `((k+2)<<4)\|0x0C`, `group_id`, Tempo (1/64 s), k ≤ 9 Schritte (erster Schritt `\|0x40`, Flash zusätzlich `\|0x80`) | 1 |
| Gruppe in Lampe schreiben | `21`, `light_id`, `group_id` | **0** |

Gruppe 0 ist „Alle“ in der App. Die Gruppen 193–255 sind von der App reserviert (README „Putting bulbs in a group“). Gruppen sind für die erste Version nicht nötig, aber sie sind die Option, um alle Lampen eines Raums **gleichzeitig** zu schalten.

---

## 4. Body: Header, Prüfsumme, XOR

Quelle: `EF fastcon_controller.cpp:318-362` (`generate_command`), gleichlautend `BM mqtt2brMesh.py:199-241`.

Eingabe: Befehlstyp `n` (hier immer **5**), `light_id`, Inner Payload (12 Byte), Forward-Flag.

```
body[0] = (light_id // 256 & 0x0F) | ((n & 0x07) << 4) | (0x80 if forward else 0)
body[1] = Sequenznummer
body[2] = mesh_key[3]                      # "safe key"
body[3] = Prüfsumme
body[4..15] = Inner Payload (12 Byte)
```

- **Header:** Bit 0–3 = obere Bits der Adresse (bei uns immer 0), Bit 4–6 = Befehlstyp, Bit 7 = Forward (Mesh-Weiterleitung). Einzellampe: `0x80 | (5 << 4)` = **`0xD0`**.
- **Sequenz:** EF zählt ab 0 aufwärts und springt nach 254 auf 1 (`:320, :328-330`). Wiederholungen desselben Befehls verwenden das **schon fertige** Paket, also dieselbe Sequenz (`EF fastcon_controller.cpp:117-131`). Vermutlich erkennen die Lampen Duplikate daran.
- **Safe Key:** `mesh_key[3]`. BM setzt `0xff`, wenn ein Key-Byte 0 ist (`BM :203-207`), EF nicht. Bei Scan-Paketen ohne Key ist es ebenfalls `0xff` (Testvektor A, §8).
- **Prüfsumme:** 8-Bit-Summe über alle Body-Bytes außer Index 3 (`EF :337-346`).
- **XOR:**
  - `body[0..3] ^= DEFAULT_KEY` = `5e 36 7b c4` (`EF protocol.h:12`, `:349-352`)
  - `body[4..15] ^= mesh_key[i % 4]` (`EF :354-357`)
- Den Mesh-Key wandelt EF aus dem Hex-String **big-endian** in Bytes um, `"aabbccdd"` → `[aa, bb, cc, dd]` (`EF fastcon_controller.py:111-114`).

> Der Standard-Key `5e367bc4` ist auch der Schlüssel, mit dem neue Lampen angelernt werden (KD §4/§7). Steht er in der Sicherung als Lampen-`key`, ist das nicht automatisch der Mesh-Key der Installation. Der erste Test zu Hause entscheidet.

---

## 5. RF-Paket

Quelle: `EF protocol.cpp:8-43` (`get_rf_payload`), gleichlautend `BM :243-275`.

Die Lampen haben offenbar einen einfachen 2,4-GHz-Empfänger und kein BLE. Das Advertisement trägt deshalb ein eigenes Funkpaket mit Sync-Muster, Adresse und CRC. Das ist meine Deutung aus dem Code, die Quellen sagen das nicht ausdrücklich.

Aufbau (Index im Arbeitspuffer, die Bytes 0x00–0x0E sind nur Platzhalter für das Whitening, §6):

| Index | Inhalt | Bitumkehr |
|---|---|---|
| 0x0F–0x11 | `71 0F 55` (fest, `:18-20`) | ja |
| 0x12–0x14 | Adresse `C1 C2 C3` **rückwärts**, also `C3 C2 C1` (`EF protocol.h:13`, `:22-26`) | ja |
| 0x15–0x24 | Body (16 Byte, §4) | nein |
| 0x25–0x26 | CRC16, Low-Byte zuerst (`:37-40`) | nein |

- **Bitumkehr** (`reverse_8`, `EF utils.cpp:10`): Die Bytes 0x0F bis 0x0F + 3 + 3 werden bitweise gespiegelt (`:31-35`). BLE sendet LSB zuerst, der Empfänger der Lampe erwartet vermutlich MSB zuerst.
- **CRC16** (`EF utils.cpp:30-73`):
  - Startwert `0xFFFF`, Polynom `0x1021`
  - zuerst die Adressbytes in umgekehrter Reihenfolge, dann jedes Body-Byte bitgespiegelt; jeweils `crc ^= byte << 8` und dann 4 × eine Doppelrunde (also 8 Schiebeschritte)
  - Ergebnis `~reverse_16(crc) & 0xFFFF`

Länge ab 0x0F: 3 + 3 + 16 + 2 = **24 Byte**.

---

## 6. Whitening

Quelle: `EF protocol.cpp:45-58` (`prepare_payload`), `EF utils.cpp:76-113`.

```
ctx = whitening_init(0x25)          # 0x25 = 37
whitening_encode(puffer[0x00 .. Ende])
ergebnis = puffer[0x0F .. Ende]     # 24 Byte
```

Das ist das **BLE-Data-Whitening** (LFSR x⁷+x⁴+1, Startzustand = `1` + Kanalnummer), vorgeladen für **Kanal 37**. Der BLE-Controller whitet beim Senden noch einmal. Weil XOR sich selbst aufhebt, liegt auf Kanal 37 genau das rohe RF-Paket aus §5 in der Luft. Auf den Kanälen 38 und 39 kommt Unsinn an, das ist unschädlich.

**Warum 0x0F = 15 Platzhalterbytes?** BLE whitet ab dem PDU-Header. Bis zum Anfang der Fastcon-Daten liegen davor:

| PDU-Teil | Byte |
|---|---|
| PDU-Header | 2 |
| AdvA (Absenderadresse) | 6 |
| AD „Flags“ `02 01 xx` | 3 |
| AD-Kopf Manufacturer `1B FF F0 FF` | 4 |
| **Summe** | **15** |

Die 15 ist also **kein fester Protokollwert**. Sie gilt nur, wenn das Advertisement genau mit einem 3-Byte-Flags-Feld beginnt und direkt danach die Manufacturer Data kommen. ESP32 und Smartphone-App bauen es so (`EF fastcon_controller.cpp:159-174`, KD §2 `02 01 02 1B FF F0 FF …`).

> **Folgerung für unsere Integration (Hypothese, zu Hause zu prüfen):** Die Fastcon-Daten können an einer anderen Position stehen, wenn der Whitening-Vorlauf auf diese Position eingestellt wird: ohne Flags **12**, mit Flags **15**. `fastcon.py` bekommt dafür einen Parameter `whitening_offset`. Siehe §9.

---

## 7. BLE-Advertisement

Quelle: `EF fastcon_controller.cpp:133-188`, `fastcon_controller.h:146`.

```
02 01 06                       Flags (ESP32: LE General Discoverable | BR/EDR not supported)
1B FF F0 FF <24 Byte>          Manufacturer Specific Data, Company-ID 0xFFF0 (Little Endian → F0 FF)
```

Das sind 3 + 28 = **31 Byte**, also genau ein volles Legacy-Advertisement. Der Wert im Flags-Feld spielt keine Rolle (App: `02`, ESP32: `06`), es zählt nur seine Länge.

| Parameter | EF-Standard | EF „schnell“ (README) |
|---|---|---|
| Typ | `ADV_NONCONN_IND`, alle 3 Kanäle | gleich |
| Intervall | 0x20–0x40 × 0,625 ms = 20–40 ms | 0x20–0x20 = 20 ms |
| Dauer pro Befehl | 50 ms | 35 ms |
| Pause danach | 10 ms | 2 ms |
| Wiederholungen | 1 | 2 (abwechselnd zwischen den Lampen) |

Laut EF-README erreichte die schnelle Einstellung 8 Lampen in etwa 0,26 s, die Standardwerte in etwa 0,42 s. Werden Befehle verpasst, empfiehlt EF eine Dauer von 100–200 ms und mehr Sendeleistung.

**Warteschlange** (`EF fastcon_controller.cpp:16-42, 102-218`):
- höchstens **ein** wartender Befehl pro Lampe, ein neuerer ersetzt den älteren an seiner Stelle
- Wiederholungen werden reihum gesendet und nur dann wieder eingereiht, wenn kein neuerer Befehl für dieselbe Lampe wartet
- Advertisements werden nacheinander gesendet und überlappen sich nie

**Scannen stört:** Laut EF-README verpassen die Lampen auf dem ESP32 die meisten Befehle, wenn gleichzeitig dauerhaft gescannt wird („Troubleshooting“). Auf dem Laptop scannt HA dauerhaft, siehe §9.

---

## 8. Testvektoren

Alle Werte als Hex. Die Vektoren A und B stammen aus **App-Logs** (KD `FastCon_Protocol_Notes.md` §5, §7, §13), sind also unabhängig von EF. Eine Python-Portierung von EF reproduziert beide Byte für Byte. Die Sequenznummer steht nicht im Log, sie ergibt sich eindeutig aus dem Body.

**A: Scan/Wake** (Typ 0, Forward 0, Daten 12 × `00`, ohne Key → Safe Key `ff`, Daten-XOR mit Standard-Key, Sequenz `0x71`)
```
body = 5e4784b45e367bc45e367bc45e367bc4
rf   = 6db64368931d0d745c0ec63e5f0f65ca0a67aa63130bd3a4
```

**B: Provision** (Typ 2, Forward 0, Key `5e367bc4`, Sequenz `0x82`, Daten `e87072889dd4010132393037`)
```
body = 7eb4bf39b646094cc3e27ac56c0f4bf3
rf   = 6db64368931d2d8767832e4e2d87f81e0b66985a233c6ff3
```

**C: Lampe 1 an, volle Helligkeit** (Typ 5, Forward 1, Key `5e367bc4`, Sequenz 1, Inner `22 01 ff` + 9 × `00`). Dieser Vektor ist **selbst berechnet**, nur zur Regression.
```
body               = 8e37bf737c3784c45e367bc45e367bc4
rf (Offset 15)     = 6db64368931ddd0467c9e43fa00f65ca0a67aa63130b6a3d
rf (Offset 12)     = 18875220056a25e721204fef3e5c5612b0ffa247d830964c
```

Plausibilitätsprüfung: Alle Fastcon-Pakete mit Offset 15 beginnen mit `6d b6 43 68 93 1d` (whitened Sync-Muster plus Adresse). Am siebten Byte erkennt KD (§3) die Paketfamilie: `0d` = Scan (Typ 0), `2d` = Provision (Typ 2), `dd` = Typ 5. Vektor C passt dazu.

---

## 9. Senden über BlueZ (HAOS): was das für uns heißt

> **Ergebnis der Tests an echten Lampen (28.11.2026):** Die Lampen reagieren **nur**, wenn das Flags-Feld **vorne** steht (Manufacturer Data an Position 15, wie bei Android und ESP32). Ohne Flags (Typ `broadcast`, Position 12) und als UUID-Liste ohne Flags (Position 10) reagieren sie nicht, obwohl die Pakete laut Mitschnitt korrekt sind. Die Vermutung „Position egal“ aus §6 ist damit **falsch**.
>
> **Lösung ohne BlueZ-Patch:** Advertisement-Typ `peripheral` und den Adapter kurz auf `Discoverable` schalten. Dann setzt der **Kernel** das Flags-Feld vorne ein (`LX eir.c:270-298`, `BZ src/advertising.c:997-1018`). Die Integration hält den Adapter dafür während einer Befehlsserie und 3 s danach sichtbar (`advertiser.py` `hold_discoverable`).

Hier weicht die Integration von EF ab, weil wir keinen ESP32, sondern BlueZ über D-Bus verwenden.

### 9.1 BlueZ setzt die Flags ans Ende

BM berichtet, dass ein unveränderter BlueZ die Flags **hinter** die Manufacturer Data setzt und die Lampen dann nicht reagieren. BM musste BlueZ deshalb patchen (`BM python/README.md`, `python/hack-ble-flags.patch`). Der aktuelle BlueZ-Code macht das noch immer so:

- `BZ src/shared/ad.c:691-724`: `bt_ad_generate` serialisiert Service-UUIDs, Solicit-UUIDs, **Manufacturer Data**, Service Data, Name, Appearance und erst **zuletzt** `ad->data`, wo die Flags liegen.

Das passt zu §6: Hinter der Manufacturer Data verschieben die Flags nichts, aber der Vorlauf ist dann 12 statt 15 Byte. Mit dem Whitening für 15 kommt in der Luft Unsinn an.

Einen gepatchten BlueZ gibt es auf HAOS nicht.

### 9.2 Ohne Flags senden (Typ `broadcast`)

- `BZ src/advertising.c:867-903` (`parse_discoverable`): Beim Typ `broadcast` ohne `Discoverable` setzt BlueZ **keine** Flags. Flags lassen sich für `broadcast` auch nicht erzwingen (`:1606` „Broadcast cannot set flags“).
- `LX net/bluetooth/eir.c:245-305` (`eir_create_adv_data`): Der Kernel setzt **vorne** Flags davor, wenn Discoverable verlangt ist **oder der Adapter BR/EDR abgeschaltet hat** (`LE_AD_NO_BREDR`). Ein normaler Laptop-Adapter hat BR/EDR an, dann kommen keine Flags dazu.

Ergebnis: `1B FF F0 FF <24 Byte>` direkt nach der AdvA, also **Offset 12**. Mit `whitening_offset = 12` müsste das rohe RF-Paket wieder richtig in der Luft liegen.

**Plan:**
1. `fastcon.py` mit `whitening_offset` (Standard 15 wie EF, für BlueZ 12)
2. Zu Hause mit Lampe 1 nacheinander Offset 12 und 15 probieren. Funktioniert keiner, als Nächstes Key-Kandidat 2.
3. Wenn nötig: Offset automatisch aus den Adaptereinstellungen ableiten (BR/EDR an → 12, aus → 15), über mgmt „Read Controller Info“

### 9.3 Fallback ohne bluetoothd: Kernel-mgmt-Socket

`MGMT_OP_ADD_ADVERTISING` nimmt die Advertising-Daten **roh** entgegen. Enthalten sie schon Flags, übernimmt der Kernel sie unverändert und setzt keine eigenen davor (`LX eir.c:260-265`). So lässt sich exakt das Format von ESP32 und App senden (`02 01 06 1B FF F0 FF …`, Offset 15). BMs Node-Version macht das über `btmgmt add-adv -d` (`BM mqtt2brMesh.py:359`). Dafür braucht der HA-Container `CAP_NET_ADMIN`. HA nutzt den mgmt-Socket bereits selbst (z. B. für die Adapter-Wiederherstellung), aber für uns ist das ungeprüft. Wir nehmen diesen Weg nur, wenn §9.2 scheitert.

### 9.4 D-Bus-Details

- **Rechte:** `BZ src/bluetooth.conf:10-28`. bluetoothd (root) darf `org.bluez.LEAdvertisement1` und `org.freedesktop.DBus.Properties` bei uns aufrufen, jeder darf `org.bluez` aufrufen. HA Core läuft als root. Die D-Bus-Policy von BM (`BM python/bluez-brmesh.conf`) war nur nötig, weil BM nicht als root lief.
- **Objekt:** eigenes `org.bluez.LEAdvertisement1` mit `Type = "broadcast"`, `ManufacturerData = {0xFFF0: <24 Byte>}` und `GetAll` über `org.freedesktop.DBus.Properties`; dazu `RegisterAdvertisement` am `org.bluez.LEAdvertisingManager1` des Adapters
- **Intervall:** `MinInterval`/`MaxInterval` in ms (≥ 20), nicht experimentell (`BZ src/advertising.c:1359-1360`, `doc/org.bluez.LEAdvertisement.rst:209-227`). Kernel und Controller müssen Advertising-Parameter unterstützen.
- **Daten im Betrieb ändern:** BlueZ wertet `PropertiesChanged` an einem registrierten Advertisement aus und aktualisiert es (`BZ src/advertising.c` `properties_changed`). Das spart Register und Unregister bei mehreren Befehlen hintereinander. Ob das schneller ist, messen wir in Schritt 3.
- BM registriert pro Befehl, sendet 100 ms lang und meldet wieder ab (`BM :373-383`). Das ist unser Ausgangspunkt.

### 9.5 Parallel zum HA-Scan

Offen: Erlaubt der Intel-Controller im Acer Advertising neben dem dauerhaften passiven Scan von HA, und verpassen die Lampen dann Befehle? EF hat auf dem ESP32 deutliche Ausfälle gesehen (§7). Laptop-Controller teilen die Funkzeit selbst auf. Das messen wir zu Hause, Stellschrauben sind Sendedauer und Wiederholungen.

---

## 9a. Mitschnitt der BRmesh-iOS-App (28.11.2026, eigene Spots)

Mit `tools/sniff_all.py` (Windows/bleak) mitgeschnitten und mit `tools/decode_sniff.py` entschlüsselt:

- iOS-Apps dürfen keine Manufacturer Data senden. Die App packt die 24 Byte deshalb in **13 16-Bit-Service-UUIDs** (Little Endian; die letzte UUID ist Füllmaterial). Das Advertisement ist verbindbar (`ADV_IND`), hat **Flags vorne** und liegt damit an **Position 13**. Die Lampen nehmen das an. Die Position hängt also nur am Whitening, wie in §6 vermutet.
- Header `d0`, Safe Key = letztes Byte des Mesh-Keys, Body wie in §4.

| Aktion in der App | Inner Payload |
|---|---|
| an / aus | `22 01 80` / `22 01 00` |
| Rot | `72 01 ff 00 ff 00 00 00` |
| Grün | `72 01 ff 00 00 ff 00 00` |
| Gelb | `72 01 ff 00 ff ff 00 00` |
| Pink | `72 01 ff 77 ff 00 00 00` |
| Weiß | `72 01 ff 00 00 00 7f 7f` |
| Helligkeit ca. 41 % | `22 01 34` (**ohne** An-Bit) |
| Helligkeit 100 % | `22 01 7f` (**ohne** An-Bit) |

Weitere Befehle der App (Mitschnitt 28.11.2026, 15:11–15:14):

| Aktion | Inner Payload | Deutung |
|---|---|---|
| App-Gruppe an / aus | `43 2a a8 fd 80` / `43 2a a8 fd 00` | Gruppenbefehl wie §3, Gruppe **253** (temporäre App-Gruppe) |
| (automatisch) | `89 00 1a 0b 1c 06 0f 0e` | vermutlich **Uhrzeit-Sync**: Befehl 9, Länge 7, Ziel `00` (alle), 26-11-28, Wochentag 6 (Samstag), 15:14, gesendet um 15:14:40 |

Farbbefehle senden die App immer mit `ff` (an, volle Helligkeit). Die Helligkeit stellt sie getrennt mit der Kurzform **ohne** Bit 7 ein, wie BM `Brightness()` (`BM mqtt2brMesh.py:428-433`). Weiß kennt die App nur als `7f 7f`, einen Regler für die Farbtemperatur gibt es bei diesen Spots offenbar nicht.

## 9b. Mesh-Key aus der Sicherung der App (so haben wir es gemacht)

Den App-Schlüssel veröffentlichen wir nicht. Der Weg lässt sich mit der eigenen App aber leicht nachvollziehen:

1. Das BRmesh-APK (Android-Paket `com.brgd.brblmesh`) mit einem Decompiler wie [jadx](https://github.com/skylot/jadx) öffnen.
2. Nach dem String `BRMESH_BACKUP` (Präfix des Dateinamens) und der Klasse `AESOperator` suchen. Sie verwendet `AES/CBC/PKCS5Padding` mit einem **16 Zeichen langen Schlüssel, der als String-Konstante** in der Klasse steht. Diese Konstante ist der gesuchte Schlüssel.
3. Die Datei `BRMESH_BACKUP<yyyyMMddhhmmss>.json` ist Base64-Text, kein JSON. Dekodieren und mit AES-128-CBC entschlüsseln. Das Python-Beispiel steht in [protocol-en.md](protocol-en.md#reading-the-mesh-key-from-the-app-backup-how-we-did-it). Den IV haben wir nicht ermittelt. Bei CBC macht ein falscher IV nur den ersten 16-Byte-Block unlesbar, die gesuchten Felder stehen weiter hinten.
4. Im entschlüsselten JSON ist **`Ctrlkey`** der Mesh-Key. `BleDv[]` enthält je Lampe `addr` (Adresse), `name` und `groupId`. Das Feld `key` der Lampen ist der Standard-Anlernschlüssel `5e367bc4`, nicht der Mesh-Key.

## 10. Offene Punkte

| Punkt | Wie klären |
|---|---|
| ~~Mesh-Key: Lampen-`key` (= Standard-/Anlern-Key) oder `Ctrlkey`?~~ Geklärt: der **`Ctrlkey`** der Sicherung ist der Mesh-Key | Mitschnitt der App |
| ~~Whitening-Offset 12 über BlueZ ohne Flags~~ Geht nicht, Flags müssen vorne stehen (§9) | Test mit Lampe 1 |
| ~~Weiß: nur `7f 7f` (eine Weißstufe) oder echte Kalt/Warm-Kanäle?~~ Geklärt: bei Lampen mit Farbtemperatur steuert Byte 4 Warmweiß (`ff 00`) und Byte 5 Kaltweiß (`00 ff`); unsere Spots mit einer Weiß-LED reagieren darauf nicht (ungeklärt: ob Werte über `7f` ungültig sind) | Test mit Warm-/Kaltweiß-Lampen |
| Prüfen die Lampen die Sequenznummer (Duplikate, Neustart von HA)? | Test: denselben Befehl zweimal, HA neu starten |
| Gruppen aus der Sicherung (`groupId`) für gleichzeitiges Schalten? | später, §3 |
