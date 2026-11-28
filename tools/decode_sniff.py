"""Decode Fastcon packets from sniff_all.py output (manufacturer data or UUID lists).

Usage: py -3.13 tools/decode_sniff.py <sniff_output.txt> <mesh_key_hex>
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


def decode(data: bytes, key: bytes):
    for skip in range(40):
        r = f.whiten(data, skip=skip)
        i = r.find(HEAD)
        if i >= 0 and len(r) >= i + 24:
            b = r[i + 6 : i + 22]
            h = bytes(x ^ y for x, y in zip(b[:4], f.DEFAULT_KEY))
            p = bytes(x ^ key[j & 3] for j, x in enumerate(b[4:]))
            crc = f.crc16(f.FASTCON_ADDRESS, b) == r[i + 22] | r[i + 23] << 8
            return f"pos={skip + i} hdr={h[0]:02x} seq={h[1]} safe={h[2]:02x} inner={p[:8].hex()} crc={crc}"
    return None


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit("usage: decode_sniff.py <sniff_output.txt> <mesh_key_hex>")
    key = bytes.fromhex(sys.argv[2])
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


if __name__ == "__main__":
    main()
