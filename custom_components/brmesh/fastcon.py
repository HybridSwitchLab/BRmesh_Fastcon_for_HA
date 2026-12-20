"""Broadlink Fastcon (BRmesh) packet encoding.

Pure protocol code without Home Assistant dependencies. Ported from
dennispg/esphome-fastcon (MIT, (c) 2025 Dennis George), see docs/protocol.md.
"""

from __future__ import annotations

DEFAULT_KEY = bytes.fromhex("5e367bc4")
FASTCON_ADDRESS = bytes.fromhex("c1c2c3")
MANUFACTURER_ID = 0xFFF0
RF_HEADER = b"\x71\x0f\x55"

CMD_SCAN = 0
CMD_PROVISION = 2
CMD_CONTROL = 5

# Whitening lead-in: bytes BLE whitens before our manufacturer payload.
# 15 = PDU header(2) + AdvA(6) + Flags AD(3) + manufacturer AD header(4) (ESP32/app).
# 12 = same without Flags AD (BlueZ "broadcast" type), see docs/protocol.md section 9.
OFFSET_WITH_FLAGS = 15
OFFSET_NO_FLAGS = 12

# iOS app style: payload as 16-bit service UUIDs (little endian pairs).
# BlueZ broadcast, no Flags: PDU header(2) + AdvA(6) + UUID AD header(2) = 10.
OFFSET_UUID_NO_FLAGS = 10

INNER_LEN = 12


def payload_to_uuids(payload: bytes) -> list[str] | None:
    """Split an even-length payload into 16-bit UUID strings; None if a pair repeats."""
    vals = [payload[i] | payload[i + 1] << 8 for i in range(0, len(payload), 2)]
    if len(set(vals)) != len(vals):
        return None  # BlueZ would drop the duplicate UUID
    return [f"0000{v:04x}-0000-1000-8000-00805f9b34fb" for v in vals]


def parse_mesh_key(key: str) -> bytes:
    """Parse an 8 hex character mesh key (big-endian, like esphome-fastcon)."""
    key = key.replace(" ", "").strip()
    if len(key) != 8:
        raise ValueError("mesh key must be 8 hex characters")
    return bytes.fromhex(key)


def _rev8(d: int) -> int:
    return int(f"{d:08b}"[::-1], 2)


def _rev16(d: int) -> int:
    return int(f"{d:016b}"[::-1], 2)


def crc16(addr: bytes, data: bytes) -> int:
    """CRC as in esphome-fastcon utils.cpp crc16()."""
    crc = 0xFFFF
    for b in [*reversed(addr), *(_rev8(x) for x in data)]:
        crc ^= b << 8
        for _ in range(4):
            tmp = (crc << 1) & 0xFFFF
            if crc & 0x8000:
                tmp ^= 0x1021
            crc = (tmp << 1) & 0xFFFF
            if tmp & 0x8000:
                crc ^= 0x1021
    return ~_rev16(crc) & 0xFFFF


def whiten(data: bytes, channel: int = 37, skip: int = 0) -> bytes:
    """BLE data whitening (x^7+x^4+1); the first `skip` LFSR bytes are discarded."""
    lfsr = 0x40 | channel  # bit 6 = 1, bits 0..5 = channel
    out = bytearray()
    for i in range(skip + len(data)):
        mask = 0
        for bit in range(8):
            fb = lfsr & 1  # output bit = position 6 of the spec register
            mask |= fb << bit
            lfsr >>= 1
            if fb:
                lfsr ^= 0x44  # feedback into positions 0 and 4
        if i >= skip:
            out.append(data[i - skip] ^ mask)
    return bytes(out)


def build_body(
    cmd_type: int,
    sequence: int,
    inner: bytes,
    mesh_key: bytes | None,
    forward: bool = True,
    light_id: int = 0,
) -> bytes:
    """16 byte body: header, sequence, safe key, checksum, XORed inner payload."""
    if len(inner) > INNER_LEN:
        raise ValueError("inner payload longer than 12 bytes")
    inner = inner.ljust(INNER_LEN, b"\x00")
    data_key = mesh_key or DEFAULT_KEY
    safe_key = mesh_key[3] if mesh_key and all(mesh_key) else 0xFF
    body = bytearray(
        [
            ((light_id >> 8) & 0x0F) | ((cmd_type & 0x07) << 4) | (0x80 if forward else 0),
            sequence & 0xFF,
            safe_key,
            0,
        ]
    )
    body += inner
    body[3] = (sum(body) - body[3]) & 0xFF
    for i in range(4):
        body[i] ^= DEFAULT_KEY[i]
    for i in range(INNER_LEN):
        body[4 + i] ^= data_key[i & 3]
    return bytes(body)


def rf_payload(body: bytes, whitening_offset: int = OFFSET_WITH_FLAGS) -> bytes:
    """24 byte manufacturer payload (after the F0 FF company id)."""
    head = bytes(_rev8(b) for b in RF_HEADER + FASTCON_ADDRESS[::-1])
    crc = crc16(FASTCON_ADDRESS, body)
    raw = head + body + bytes([crc & 0xFF, crc >> 8])
    return whiten(raw, skip=whitening_offset)


# ---- receiving: find Fastcon packets in advertisements (key discovery) ----

RF_HEAD = bytes(_rev8(b) for b in RF_HEADER + FASTCON_ADDRESS[::-1])
_UUID16_BASE = "-0000-1000-8000-00805f9b34fb"


def find_packet(data: bytes, skips=range(8, 19)) -> bytes | None:
    """Return the encrypted 16-byte body if `data` holds a CRC-valid Fastcon packet.

    `data` starts where the Fastcon bytes start (after F0 FF, or the UUID list). The
    whitening position is unknown (10, 12, 13 or 15 in practice), so a small range is tried.
    """
    for skip in skips:
        r = whiten(data, skip=skip)
        i = r.find(RF_HEAD)
        if i >= 0 and len(r) >= i + 24:
            body = r[i + 6 : i + 22]
            if crc16(FASTCON_ADDRESS, body) == r[i + 22] | r[i + 23] << 8:
                return body
    return None


def key_from_body(body: bytes) -> bytes:
    """Inner payloads are zero-padded and the last 4 bytes are almost always zero, so the
    last 4 encrypted bytes are the mesh key (take a majority over several packets)."""
    return body[12:16]


def inner_from_body(body: bytes, key: bytes) -> bytes:
    return bytes(x ^ key[j & 3] for j, x in enumerate(body[4:16]))


def adv_candidates(
    raw: bytes | None, manufacturer_data: dict[int, bytes], service_uuids: list[str]
) -> list[bytes]:
    """Byte strings that may carry a Fastcon packet: manufacturer data 0xFFF0 (Android app,
    ESP32) or a 16-bit service UUID list (iOS app). Raw advertising data keeps the UUID order."""
    out: list[bytes] = []
    if raw:
        i = 0
        while i + 1 < len(raw) and raw[i]:
            length, ad_type, value = raw[i], raw[i + 1], raw[i + 2 : i + 1 + raw[i]]
            if ad_type == 0xFF and value[:2] == b"\xf0\xff":
                out.append(value[2:])
            elif ad_type in (0x02, 0x03) and len(value) >= 24:
                out.append(value)
            i += 1 + length
    if (mfr := manufacturer_data.get(MANUFACTURER_ID)) is not None and len(mfr) >= 24:
        out.append(mfr)
    u16 = [u[4:8] for u in service_uuids if u.startswith("0000") and u.endswith(_UUID16_BASE)]
    if len(u16) >= 12:
        out.append(b"".join(bytes.fromhex(u)[::-1] for u in u16))
    return out


# ---- light data (docs/protocol.md section 2) ----


def brightness_to_fastcon(brightness: int) -> int:
    """Home Assistant brightness 0..255 -> Fastcon 1..127."""
    return max(1, min(127, round(brightness * 127 / 255)))


def light_off() -> bytes:
    return b"\x00"


def light_on(brightness: int = 127) -> bytes:
    """Short form: on + brightness (1..127), bulb keeps its color."""
    return bytes([0x80 | max(1, min(127, brightness))])


def light_color(
    brightness: int, red: int, green: int, blue: int, warm: int = 0, cold: int = 0
) -> bytes:
    """Long form: on + brightness, then blue, red, green, warm, cold."""
    return bytes([0x80 | max(1, min(127, brightness)), blue, red, green, warm, cold])


MIN_COLOR_TEMP_KELVIN = 2700
MAX_COLOR_TEMP_KELVIN = 6500


def light_white(brightness: int) -> bytes:
    """White mode as captured from the app (ff 00 00 00 7f 7f at full brightness)."""
    return light_color(brightness, 0, 0, 0, 0x7F, 0x7F)


def light_color_temp(
    brightness: int,
    kelvin: int,
    min_kelvin: int = MIN_COLOR_TEMP_KELVIN,
    max_kelvin: int = MAX_COLOR_TEMP_KELVIN,
) -> bytes:
    """Warm/cold white mix: warm (byte 4) at min_kelvin, cold (byte 5) at max_kelvin."""
    clamped = max(min_kelvin, min(max_kelvin, kelvin))
    cold = round((clamped - min_kelvin) * 255 / (max_kelvin - min_kelvin))
    warm = 255 - cold
    return light_color(brightness, 0, 0, 0, warm, cold)


def single_inner(light_id: int, light_data: bytes) -> bytes:
    return bytes([((len(light_data) + 1) << 4) | 2, light_id & 0xFF]) + light_data


def group_inner(group_id: int, light_data: bytes) -> bytes:
    """One broadcast all bulbs of a group obey (group 0 = all), esphome-fastcon send_group."""
    return bytes([((len(light_data) + 3) << 4) | 3, 0x2A, 0xA8, group_id & 0xFF]) + light_data


def set_group_inner(light_id: int, group_id: int) -> bytes:
    """Store a group number in one bulb (send with forward=False), esphome-fastcon send_set_group."""
    return bytes([0x21, light_id & 0xFF, group_id & 0xFF])


class FastconEncoder:
    """Builds manufacturer payloads and keeps the sequence counter."""

    def __init__(self, mesh_key: bytes, whitening_offset: int = OFFSET_WITH_FLAGS) -> None:
        if len(mesh_key) != 4:
            raise ValueError("mesh key must be 4 bytes")
        self.mesh_key = mesh_key
        self.whitening_offset = whitening_offset
        self._sequence = 0

    def set_sequence(self, sequence: int) -> None:
        self._sequence = sequence & 0xFF

    def _next_sequence(self) -> int:
        # esphome-fastcon: starts at 0, after 254 continues at 1
        seq = self._sequence
        self._sequence = 1 if seq + 1 >= 255 else seq + 1
        return seq

    def encode(self, inner: bytes, light_id: int = 0, forward: bool = True) -> bytes:
        return self._encode(inner, light_id, forward)

    def _encode(self, inner: bytes, light_id: int = 0, forward: bool = True) -> bytes:
        body = build_body(
            CMD_CONTROL, self._next_sequence(), inner, self.mesh_key, forward, light_id
        )
        return rf_payload(body, self.whitening_offset)

    def single(self, light_id: int, light_data: bytes) -> bytes:
        return self._encode(single_inner(light_id, light_data), light_id)

    def group(self, group_id: int, light_data: bytes) -> bytes:
        return self._encode(group_inner(group_id, light_data))
