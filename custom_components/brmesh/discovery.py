"""Listen to Home Assistant's Bluetooth scanner and pick up the mesh key and light addresses
from what the BRmesh app sends (used by the config flow)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable

from homeassistant.components.bluetooth import (
    BluetoothCallbackMatcher,
    BluetoothChange,
    BluetoothScanningMode,
    BluetoothServiceInfoBleak,
    async_register_callback,
)
from homeassistant.core import HomeAssistant, callback

from . import fastcon


class FastconCollector:
    """Collects distinct CRC-valid Fastcon packets and derives key, lights and groups."""

    def __init__(self) -> None:
        self._bodies: set[bytes] = set()
        self._cancel: Callable[[], None] | None = None

    @callback
    def async_start(self, hass: HomeAssistant) -> None:
        if self._cancel is None:
            # connectable=False: also non-connectable advertisements, from local adapters and proxies
            self._cancel = async_register_callback(
                hass, self._on_adv, BluetoothCallbackMatcher(connectable=False), BluetoothScanningMode.PASSIVE
            )

    @callback
    def async_stop(self) -> None:
        if self._cancel is not None:
            self._cancel()
            self._cancel = None

    @callback
    def _on_adv(self, info: BluetoothServiceInfoBleak, change: BluetoothChange) -> None:
        mfr = info.manufacturer_data
        uuids = info.service_uuids
        if fastcon.MANUFACTURER_ID not in mfr and len(uuids) < 12:
            return  # cheap pre-filter, most advertisements are something else
        for data in fastcon.adv_candidates(getattr(info, "raw", None), mfr, uuids):
            if (body := fastcon.find_packet(data)) is not None:
                self._bodies.add(body)

    @property
    def packets(self) -> int:
        return len(self._bodies)

    @property
    def key(self) -> bytes | None:
        """Majority over distinct packets; needs at least two that agree."""
        votes = Counter(fastcon.key_from_body(b) for b in self._bodies)
        if not votes:
            return None
        best, n = votes.most_common(1)[0]
        return best if n >= 2 else None

    def lights_and_groups(self) -> tuple[list[int], list[int]]:
        key = self.key
        lights: set[int] = set()
        groups: set[int] = set()
        if key is None:
            return [], []
        for body in self._bodies:
            inner = fastcon.inner_from_body(body, key)
            if inner[0] & 0x0F == 2 and inner[0] >> 4 in (2, 7) and inner[1]:  # 22 / 72 <light>
                lights.add(inner[1])
            elif inner[0] & 0x0F == 3 and inner[1:3] == b"\x2a\xa8":  # 43 2a a8 <group>
                groups.add(inner[3])
        return sorted(lights), sorted(groups)
