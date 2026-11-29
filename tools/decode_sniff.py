"""Decode Fastcon packets from sniff_all.py output (manufacturer data or UUID lists).

Usage: py -3.13 tools/decode_sniff.py <sniff_output.txt> [mesh_key_hex]
Without a key it prints the mesh key found in each packet.
"""

import importlib.util
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "fastcon", Path(__file__).parents[1] / "custom_components/brmesh/fastcon.py"
)
f = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(f)

HEAD = bytes(f._rev8(b) for b in f.RF_HEADER + f.FASTCON_ADDRESS[::-1])


def find_body(data: bytes):
    """Locate the Fastcon RF packet; return (position, encrypted 16-byte body, crc ok) or None."""
    for skip in range(40):
        r = f.whiten(data, skip=skip)
        i = r.find(HEAD)
        if i >= 0 and len(r) >= i + 24:
            b = r[i + 6 : i + 22]
            return skip + i, b, f.crc16(f.FASTCON_ADDRESS, b) == r[i + 22] | r[i + 23] << 8
    return None


def guess_key(body: bytes) -> bytes:
    """The inner payload is zero-padded to 12 bytes and every command leaves its last 4 bytes
    zero, so the last 4 encrypted body bytes are the mesh key itself (XOR with zero)."""
    return body[12:16]


def decode(data: bytes, key: bytes | None):
    found = find_body(data)
    if not found:
        return None
    pos, b, crc = found
    h = bytes(x ^ y for x, y in zip(b[:4], f.DEFAULT_KEY))
    if key is None:
        k = guess_key(b)
        # cross-check: the header's "safe key" byte is the key's last byte
        return f"pos={pos} hdr={h[0]:02x} seq={h[1]} crc={crc} mesh_key={k.hex()} safe_key_match={h[2] == k[3]}"
    p = bytes(x ^ key[j & 3] for j, x in enumerate(b[4:]))
    return f"pos={pos} hdr={h[0]:02x} seq={h[1]} safe={h[2]:02x} inner={p[:8].hex()} crc={crc}"


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("usage: decode_sniff.py <sniff_output.txt> [mesh_key_hex]  (without key: find the key)")
    key = bytes.fromhex(sys.argv[2]) if len(sys.argv) > 2 else None
    votes: dict[str, int] = {}
    for line in Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace").splitlines():
        t = line.split()
        if len(t) < 4:
            continue
        cands = []
        us = [x[1:] for x in t if x.startswith("u") and len(x) == 5]
        if us:
            cands.append(("uuid", b"".join(bytes.fromhex(x)[::-1] for x in us)))
        cands += [("mfr", bytes.fromhex(x[6:])) for x in t if x.startswith("mfff0=")]
        for kind, d in cands:
            res = decode(d, key)
            if res:
                print(t[0], t[1], t[2], kind, res)
                if key is None and (found := find_body(d)) and found[2]:
                    votes[guess_key(found[1]).hex()] = votes.get(guess_key(found[1]).hex(), 0) + 1
    if key is None:
        if not votes:
            sys.exit("no Fastcon packets found")
        best, n = max(votes.items(), key=lambda kv: kv[1])
        total = sum(votes.values())
        # a few command types (e.g. the app's time sync) fill the last bytes, so take the majority
        print(f"\nmesh key: {best}  ({n} of {total} packets agree{'' if n >= 2 else ', capture more packets to be sure'})")


if __name__ == "__main__":
    main()
