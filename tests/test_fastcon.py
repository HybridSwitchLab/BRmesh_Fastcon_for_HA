"""Tests for fastcon.py. Vectors A/B: BRmesh app logs (KDragon75/fastcon notes 5, 7, 13)."""

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "fastcon", Path(__file__).parents[1] / "custom_components/brmesh/fastcon.py"
)
fc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fc)

KEY = bytes.fromhex("5e367bc4")


def test_vector_a_scan():
    body = fc.build_body(fc.CMD_SCAN, 0x71, bytes(12), None, forward=False)
    assert body.hex() == "5e4784b45e367bc45e367bc45e367bc4"
    assert fc.rf_payload(body).hex() == "6db64368931d0d745c0ec63e5f0f65ca0a67aa63130bd3a4"


def test_vector_b_provision():
    inner = bytes.fromhex("e87072889dd4010132393037")
    body = fc.build_body(fc.CMD_PROVISION, 0x82, inner, KEY, forward=False)
    assert body.hex() == "7eb4bf39b646094cc3e27ac56c0f4bf3"
    assert fc.rf_payload(body).hex() == "6db64368931d2d8767832e4e2d87f81e0b66985a233c6ff3"


def test_vector_c_light1_on():
    enc = fc.FastconEncoder(KEY)
    enc._sequence = 1
    assert enc.single(1, fc.light_on(127)).hex() == "6db64368931ddd0467c9e43fa00f65ca0a67aa63130b6a3d"
    enc = fc.FastconEncoder(KEY, fc.OFFSET_NO_FLAGS)
    enc._sequence = 1
    assert enc.single(1, fc.light_on(127)).hex() == "18875220056a25e721204fef3e5c5612b0ffa247d830964c"


def test_whitening_is_involution():
    data = bytes(range(24))
    assert fc.whiten(fc.whiten(data, skip=12), skip=12) == data


def test_light_data():
    assert fc.light_off() == b"\x00"
    assert fc.light_on(0) == b"\x81"
    assert fc.light_color(127, 255, 0, 0) == bytes.fromhex("ff00ff000000")  # B, R, G order
    assert fc.light_white(127) == bytes.fromhex("ff0000007f7f")
    assert fc.single_inner(1, b"\x80") == bytes.fromhex("220180")
    assert fc.single_inner(1, fc.light_color(0x65, 255, 0, 0))[:3] == bytes.fromhex("7201e5")
    assert fc.group_inner(0, b"\xff") == bytes.fromhex("432aa800ff")
    assert fc.brightness_to_fastcon(255) == 127
    assert fc.brightness_to_fastcon(1) == 1


def test_light_color_temp():
    assert fc.light_color_temp(127, 2700) == bytes.fromhex("ff000000ff00")  # full warm
    assert fc.light_color_temp(127, 6500) == bytes.fromhex("ff00000000ff")  # full cold
    assert fc.light_color_temp(127, 4600) == bytes.fromhex("ff0000007f80")  # neutral midpoint
    assert fc.light_color_temp(64, 2000) == bytes.fromhex("c0000000ff00")   # clamped below min
    assert fc.light_color_temp(64, 7000) == bytes.fromhex("c000000000ff")   # clamped above max


def test_sequence_wraps():
    enc = fc.FastconEncoder(KEY)
    seqs = [enc._next_sequence() for _ in range(257)]
    assert seqs[:3] == [0, 1, 2] and seqs[254] == 254 and seqs[255] == 1


FAKE_KEY = bytes.fromhex("1a2b3c4d")


@pytest.mark.parametrize("offset", [fc.OFFSET_WITH_FLAGS, fc.OFFSET_NO_FLAGS, 13, fc.OFFSET_UUID_NO_FLAGS])
def test_find_packet_and_key(offset):
    enc = fc.FastconEncoder(FAKE_KEY, offset)
    for light in (1, 8, 14):
        payload = enc.single(light, fc.light_color(100, 255, 0, 0))
        body = fc.find_packet(payload)
        assert body is not None
        assert fc.key_from_body(body) == FAKE_KEY
        inner = fc.inner_from_body(body, FAKE_KEY)
        assert inner[:2] == bytes([0x72, light])


def test_adv_candidates_manufacturer_and_uuids():
    enc = fc.FastconEncoder(FAKE_KEY, 13)
    enc.set_sequence(7)
    payload = enc.single(3, fc.light_off())
    # Android/ESP style: manufacturer data
    assert fc.adv_candidates(None, {0xFFF0: payload}, []) == [payload]
    # iOS style: 12 UUIDs (+1 filler) in order; raw AD keeps the order
    uuids = fc.payload_to_uuids(payload) or []
    raw = bytes([2, 1, 6, 1 + 26, 0x03]) + payload + b"\x18\x19"
    assert payload + b"\x18\x19" in fc.adv_candidates(raw, {}, [])
    assert fc.find_packet(fc.adv_candidates(None, {}, uuids)[0]) is not None
    assert fc.find_packet(b"\x00" * 24) is None


def test_payload_length_and_key():
    assert len(fc.FastconEncoder(KEY).single(14, fc.light_color(50, 1, 2, 3))) == 24
    assert fc.parse_mesh_key("5E36 7BC4") == KEY
    with pytest.raises(ValueError):
        fc.parse_mesh_key("123")
