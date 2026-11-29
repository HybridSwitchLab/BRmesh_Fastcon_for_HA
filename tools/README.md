# Tools: sniffing and decoding Fastcon packets

Small scripts to see what your BRmesh app (or this integration) actually sends. They run on any PC with Bluetooth and Python 3.10+ (Windows, Linux, macOS) and use [bleak](https://pypi.org/project/bleak/) for scanning.

```
pip install bleak
```

## sniff_all.py: record every nearby advertisement

```
python tools/sniff_all.py [seconds] [min_rssi] > capture.txt
python tools/sniff_all.py 180 -80 > capture.txt
```

Prints each distinct advertisement once: manufacturer data (`mXXXX=`), 16-bit service UUIDs (`uXXXX`), the advertisement type and the Flags field. Use this one first: the **iOS** BRmesh app sends Fastcon packets as a list of service UUIDs, not as manufacturer data.

Hold the phone (or the HA host) close to the PC while recording. Very short advertisements (around 100 ms) are often missed by the PC's scanner; raise the integration's send duration temporarily to 1000 ms when you want to capture its packets.

## decode_sniff.py: decrypt Fastcon packets

```
python tools/decode_sniff.py capture.txt              # find the mesh key
python tools/decode_sniff.py capture.txt <mesh_key>   # decrypt with a known key
```

**Without a key** it prints the key found in each packet (`mesh_key=`) and a majority vote at the end. This works because every inner payload is zero-padded to 12 bytes and the data part is only XORed with the mesh key. The last 4 encrypted bytes are therefore the key itself. A few command types (e.g. the app's time sync) fill those bytes, which is why the vote is taken over several packets. `safe_key_match=True` cross-checks the key's last byte against the packet header.

For every Fastcon packet in a `sniff_all.py` capture, prints:

| Field | Meaning |
|---|---|
| `uuid` / `mfr` | sent as service UUID list (iOS app) or manufacturer data (Android app, ESP32, this integration) |
| `pos` | position of the packet in the over-the-air PDU (13 for the iOS app, 15 with Flags first) |
| `hdr` | header byte, `d0` = control command with forward bit |
| `seq` | sequence number |
| `inner` | decrypted inner payload, see `docs/protocol.md` §3 and §9a |
| `crc` | `True` if the packet's CRC is valid |

A valid CRC with a readable inner payload (`22 <light> ..`, `72 <light> ..`, `43 2a a8 <group> ..`) confirms the mesh key. With a wrong key the inner payload is garbage, but `pos` and `crc` are still correct, because they don't depend on the key.

## sniff_fastcon.py: manufacturer data only

```
python tools/sniff_fastcon.py [seconds]
```

Older, simpler variant: prints only advertisements with company ID `0xFFF0` and how often each was received. It does not see the iOS app's packets.

## Contributing captures

If your bulbs behave differently (other colour channels, colour temperature, effects), a capture of the app doing that action, with the decoded `inner` column and the action you performed, is the most useful bug report. Never post your mesh key.
