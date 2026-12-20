"""Send Fastcon payloads as BLE advertisements through BlueZ (D-Bus).

No `from __future__ import annotations` here: dbus-fast reads D-Bus
signatures from the annotation strings.
"""

import asyncio
import itertools
import logging
import time

from dbus_fast import BusType, Message, MessageType, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.service import PropertyAccess, ServiceInterface, dbus_property, method

from .fastcon import MANUFACTURER_ID

_LOGGER = logging.getLogger(__name__)

BLUEZ = "org.bluez"
ADV_MANAGER = "org.bluez.LEAdvertisingManager1"
PATH_BASE = "/io/github/hybridswitchlab/brmesh/adv"


class AdvertiseError(Exception):
    """BlueZ refused the advertisement."""


class _Advertisement(ServiceInterface):
    def __init__(
        self, payload: bytes, interval_ms: int, uuids: list[str] | None = None, adv_type: str = "broadcast"
    ) -> None:
        super().__init__("org.bluez.LEAdvertisement1")
        self._type = adv_type
        self._payload = payload
        self._interval = interval_ms
        self._uuids = uuids or []

    @method()
    def Release(self) -> None:  # noqa: N802
        _LOGGER.debug("Advertisement released by BlueZ")

    @dbus_property(access=PropertyAccess.READ)
    def Type(self) -> "s":  # noqa: N802
        # "broadcast": BlueZ adds no Flags AD -> whitening offset 12 (docs/protocol.md 9.2)
        # "peripheral" + adapter discoverable: kernel prepends Flags AD -> offset 15 / 13 (replica)
        return self._type

    @dbus_property(access=PropertyAccess.READ)
    def ManufacturerData(self) -> "a{qv}":  # noqa: N802
        if self._uuids:
            return {}
        return {MANUFACTURER_ID: Variant("ay", self._payload)}

    @dbus_property(access=PropertyAccess.READ)
    def ServiceUUIDs(self) -> "as":  # noqa: N802
        # iOS app style (docs/protocol.md): payload carried as 16-bit UUID list
        return self._uuids

    @dbus_property(access=PropertyAccess.READ)
    def MinInterval(self) -> "u":  # noqa: N802
        return self._interval

    @dbus_property(access=PropertyAccess.READ)
    def MaxInterval(self) -> "u":  # noqa: N802
        return self._interval


class FastconAdvertiser:
    """Serialises advertisements: register, wait, unregister."""

    def __init__(self, adapter: str = "hci0") -> None:
        self._adapter_path = f"/org/bluez/{adapter}"
        self._bus: MessageBus | None = None
        self._lock = asyncio.Lock()
        self._ids = itertools.count()
        self._held: bool | None = None  # previous Discoverable value while held
        self._pairable = False  # Pairable was on and is switched off while held
        self.last_register_s = 0.0

    async def hold_discoverable(self) -> None:
        """Keep the adapter discoverable across several replica sends (kernel then puts Flags first)."""
        if self._held is not None:
            return
        bus = await self._get_bus()
        self._held = bool(await self._adapter_prop(bus, "Discoverable"))
        if not self._held:
            await self._block_pairing(bus)
            await self._adapter_prop(bus, "Discoverable", True)
            await asyncio.sleep(0.2)

    async def release_discoverable(self) -> None:
        held, self._held = self._held, None
        if held is False:
            bus = await self._get_bus()
            await self._adapter_prop(bus, "Discoverable", False)
            if self._pairable:
                await self._adapter_prop(bus, "Pairable", True)
                self._pairable = False

    async def _block_pairing(self, bus: MessageBus) -> None:
        """Nobody nearby should pair while the adapter is visible. Not needed for sending."""
        try:
            if await self._adapter_prop(bus, "Pairable"):
                self._pairable = True
                await self._adapter_prop(bus, "Pairable", False)
        except AdvertiseError as err:
            _LOGGER.debug("Pairing stays possible: %s", err)

    async def _get_bus(self) -> MessageBus:
        if self._bus is None or not self._bus.connected:
            self._bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        return self._bus

    async def _call(self, bus: MessageBus, member: str, signature: str, body: list) -> None:
        reply = await bus.call(
            Message(
                destination=BLUEZ,
                path=self._adapter_path,
                interface=ADV_MANAGER,
                member=member,
                signature=signature,
                body=body,
            )
        )
        if reply.message_type == MessageType.ERROR:
            raise AdvertiseError(f"{member}: {reply.error_name} {reply.body}")

    async def send(
        self,
        payload: bytes,
        duration_ms: int = 300,
        interval_ms: int = 20,
        uuids: list[str] | None = None,
        replica: bool = False,
    ) -> None:
        """replica: connectable type with Flags AD first, like the phone apps (adapter briefly discoverable)."""
        async with self._lock:
            bus = await self._get_bus()
            path = f"{PATH_BASE}{next(self._ids)}"
            adv_type = "peripheral" if replica else "broadcast"
            bus.export(path, _Advertisement(payload, interval_ms, uuids, adv_type))
            was_discoverable = None
            try:
                if replica and self._held is None:
                    was_discoverable = await self._adapter_prop(bus, "Discoverable")
                    if not was_discoverable:
                        await self._adapter_prop(bus, "Discoverable", True)
                        await asyncio.sleep(0.2)
                t0 = time.monotonic()
                await self._call(bus, "RegisterAdvertisement", "oa{sv}", [path, {}])
                self.last_register_s = time.monotonic() - t0
                _LOGGER.debug("Advertising %s (%s) for %d ms", payload.hex(), adv_type, duration_ms)
                try:
                    await asyncio.sleep(duration_ms / 1000)
                finally:
                    await self._call(bus, "UnregisterAdvertisement", "o", [path])
            finally:
                bus.unexport(path)
                if was_discoverable is False:
                    await self._adapter_prop(bus, "Discoverable", False)

    async def _adapter_prop(self, bus: MessageBus, name: str, value: bool | None = None):
        """Get (value None) or set a boolean org.bluez.Adapter1 property."""
        get = value is None
        reply = await bus.call(
            Message(
                destination=BLUEZ,
                path=self._adapter_path,
                interface="org.freedesktop.DBus.Properties",
                member="Get" if get else "Set",
                signature="ss" if get else "ssv",
                body=["org.bluez.Adapter1", name] if get else ["org.bluez.Adapter1", name, Variant("b", value)],
            )
        )
        if reply.message_type == MessageType.ERROR:
            raise AdvertiseError(f"Adapter {name}: {reply.error_name} {reply.body}")
        return reply.body[0].value if get else None

    def close(self) -> None:
        if self._bus is not None:
            self._bus.disconnect()
            self._bus = None
