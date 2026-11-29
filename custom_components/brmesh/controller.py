"""Command queue: one pending command per light, sent one after another."""

from __future__ import annotations

import asyncio
import logging
import random
import time

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from . import fastcon
from .advertiser import AdvertiseError, FastconAdvertiser
from .const import ADV_INTERVAL_MS, DOMAIN

_LOGGER = logging.getLogger(__name__)

LINGER_S = 3.0
GROUP_KEY = 0x10000  # queue keys outside 1..255 (light ids)
SET_GROUP_KEY = 0x20000
SEQ_MARGIN = 5  # skip a few numbers after a restart (last saves may be lost)


class BrmeshController:
    def __init__(self, hass: HomeAssistant, entry_id: str, key: bytes, adapter: str, duration_ms: int) -> None:
        self.hass = hass
        self.duration_ms = duration_ms
        self._adv = FastconAdvertiser(adapter)
        # Flags AD first + manufacturer data = Android/ESP layout, offset 15 (verified on the bulbs)
        self._enc = fastcon.FastconEncoder(key, fastcon.OFFSET_WITH_FLAGS)
        self._store: Store[dict] = Store(hass, 1, f"{DOMAIN}.{entry_id}")
        # key -> (inner payload, light_id for the header, forward bit, min duration ms)
        self._pending: dict[int, tuple[bytes, int, bool, int]] = {}
        self.lights: dict[int, object] = {}  # light_id -> BrmeshLight, for group mirroring
        self.groups: list = []  # BrmeshGroupLight entities
        self._assigned: dict[str, int] = {}  # light_id -> group number written into the bulb
        self._queued_at: dict[int, float] = {}
        self._timing: list[str] = []
        self._wake = asyncio.Event()
        self._task: asyncio.Task | None = None

    async def async_start(self) -> None:
        saved = await self._store.async_load()
        self._assigned = dict((saved or {}).get("assigned", {}))
        if saved and "sequence" in saved:
            seq = saved["sequence"] + SEQ_MARGIN
        else:
            seq = random.randint(1, 254)
        self._enc.set_sequence(1 + (seq - 1) % 254)
        self._task = self.hass.async_create_background_task(self._worker(), f"{DOMAIN} sender")

    async def async_stop(self) -> None:
        if self._task:
            self._task.cancel()
        await self._store.async_save(self._data())
        try:
            await self._adv.release_discoverable()
        except (AdvertiseError, OSError):
            pass
        self._adv.close()

    def _data(self) -> dict:
        return {"sequence": self._enc._sequence, "assigned": self._assigned}

    def sync_groups(self, desired: dict[int, int], force: bool = False) -> int:
        """Write group numbers into bulbs whose group changed (0 = no group). Returns count."""
        count = 0
        for lid in sorted(set(desired) | {int(k) for k in self._assigned}):
            gid = desired.get(lid, 0)
            if force or self._assigned.get(str(lid), 0) != gid:
                self.queue_set_group(lid, gid)
                self._assigned[str(lid)] = gid
                count += 1
        if count:
            self._store.async_delay_save(self._data, 10)
        return count

    def _write_timing(self, lines: list[str]) -> None:
        with open(self.hass.config.path("brmesh_timing.log"), "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")

    def _put(self, key: int, item: tuple[bytes, int, bool, int]) -> None:
        """Newest command per key wins; it keeps its place in the queue."""
        self._pending[key] = item
        self._queued_at.setdefault(key, time.monotonic())
        self._wake.set()

    def queue(self, light_id: int, light_data: bytes) -> None:
        self._put(light_id, (fastcon.single_inner(light_id, light_data), light_id, True, 0))

    def queue_group(self, group_id: int, light_data: bytes, member_ids: list[int]) -> None:
        """One broadcast for the whole group; drops pending commands of its members."""
        for lid in member_ids:
            self._pending.pop(lid, None)
            self._queued_at.pop(lid, None)
        self._put(GROUP_KEY + group_id, (fastcon.group_inner(group_id, light_data), 0, True, 0))

    def queue_set_group(self, light_id: int, group_id: int) -> None:
        """Write a group number into a bulb (one-off setup; sent longer to be safe)."""
        self._put(SET_GROUP_KEY + light_id, (fastcon.set_group_inner(light_id, group_id), light_id, False, 1000))

    async def _worker(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            try:
                await self._adv.hold_discoverable()
                while self._pending:
                    key = next(iter(self._pending))
                    inner, light_id, forward, min_ms = self._pending.pop(key)
                    payload = self._enc.encode(inner, light_id, forward)
                    t0 = time.monotonic()
                    queued = self._queued_at.pop(key, t0)
                    duration = max(self.duration_ms, min_ms)
                    await self._adv.send(payload, duration, ADV_INTERVAL_MS, None, replica=True)
                    if _LOGGER.isEnabledFor(logging.DEBUG):
                        msg = "key %s inner %s: on air after %.0f ms (queue %.0f ms, register %.0f ms)" % (
                            key, inner.hex(), (t0 - queued + self._adv.last_register_s) * 1000,
                            (t0 - queued) * 1000, self._adv.last_register_s * 1000,
                        )
                        _LOGGER.debug(msg)
                        self._timing.append(f"{time.strftime('%H:%M:%S')} {msg}")
                if self._timing:  # debug only: readable via the config share
                    lines, self._timing = self._timing, []
                    await self.hass.async_add_executor_job(self._write_timing, lines)
                self._store.async_delay_save(self._data, 10)
                # Linger: follow-ups go out at once and skip the ~200 ms discoverable toggle
                try:
                    await asyncio.wait_for(self._wake.wait(), LINGER_S)
                    continue
                except TimeoutError:
                    await self._adv.release_discoverable()
            except (AdvertiseError, OSError) as err:
                _LOGGER.error("Sending failed: %s", err)
                self._pending.clear()
                try:
                    await self._adv.release_discoverable()
                except (AdvertiseError, OSError):
                    pass
            if self._pending:
                self._wake.set()
