"""BRmesh light entities (no feedback from the bulbs: assumed state)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_RGB_COLOR,
    ATTR_WHITE,
    ColorMode,
    LightEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import fastcon
from .const import CONF_ALL_GROUP, CONF_COLOR_TEMP, CONF_GROUPS, CONF_LIGHTS, DOMAIN
from .controller import BrmeshController


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    controller: BrmeshController = entry.runtime_data
    lights = entry.options.get(CONF_LIGHTS, {})
    color_temp = entry.options.get(CONF_COLOR_TEMP, False)
    entities: list[LightEntity] = [
        BrmeshLight(controller, entry.entry_id, int(lid), name, color_temp) for lid, name in lights.items()
    ]
    for gid, group in entry.options.get(CONF_GROUPS, {}).items():
        members = [int(m) for m in group["members"] if str(m) in lights]
        entities.append(BrmeshGroupLight(controller, entry.entry_id, int(gid), group["name"], members, color_temp))
    if entry.options.get(CONF_ALL_GROUP, True):
        entities.append(
            BrmeshGroupLight(controller, entry.entry_id, 0, "BRmesh Alle", [int(lid) for lid in lights], color_temp)
        )
    async_add_entities(entities)


class _BrmeshBase(LightEntity, RestoreEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_assumed_state = True
    _attr_should_poll = False
    _attr_min_color_temp_kelvin = fastcon.MIN_COLOR_TEMP_KELVIN
    _attr_max_color_temp_kelvin = fastcon.MAX_COLOR_TEMP_KELVIN

    def __init__(
        self, controller: BrmeshController, unique_id: str, name: str, model: str, color_temp: bool = False
    ) -> None:
        self._controller = controller
        self._attr_unique_id = unique_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, unique_id)}, name=name, manufacturer="BRmesh (Broadlink Fastcon)", model=model
        )
        self._attr_supported_color_modes = (
            {ColorMode.RGB, ColorMode.COLOR_TEMP} if color_temp else {ColorMode.RGB, ColorMode.WHITE}
        )
        self._attr_is_on = False
        self._attr_brightness = 255
        self._attr_color_mode = ColorMode.RGB
        self._attr_rgb_color = (255, 255, 255)
        self._attr_color_temp_kelvin: int | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        await self._restore()
        self._controller.refresh_groups()

    async def _restore(self) -> None:
        if (last := await self.async_get_last_state()) is None:
            return
        self._attr_is_on = last.state == STATE_ON
        attrs = last.attributes
        if attrs.get(ATTR_BRIGHTNESS):
            self._attr_brightness = attrs[ATTR_BRIGHTNESS]
        if (mode := attrs.get("color_mode")) in self._attr_supported_color_modes:
            self._attr_color_mode = ColorMode(mode)
        if attrs.get(ATTR_RGB_COLOR):
            self._attr_rgb_color = tuple(attrs[ATTR_RGB_COLOR])
        if attrs.get(ATTR_COLOR_TEMP_KELVIN):
            self._attr_color_temp_kelvin = int(attrs[ATTR_COLOR_TEMP_KELVIN])
        if self._attr_color_mode == ColorMode.COLOR_TEMP and self._attr_color_temp_kelvin is None:
            self._attr_color_temp_kelvin = (fastcon.MIN_COLOR_TEMP_KELVIN + fastcon.MAX_COLOR_TEMP_KELVIN) // 2

    def _apply_turn_on(self, kwargs: dict[str, Any]) -> bytes:
        """Update own state from a turn_on call and return the light data to send (app style)."""
        if ATTR_WHITE in kwargs:
            self._attr_brightness = kwargs[ATTR_WHITE]
        elif ATTR_BRIGHTNESS in kwargs:
            self._attr_brightness = kwargs[ATTR_BRIGHTNESS]
        level = fastcon.brightness_to_fastcon(self._attr_brightness or 255)
        was_on = self._was_on()
        self._attr_is_on = True
        if ATTR_RGB_COLOR in kwargs:
            self._attr_color_mode = ColorMode.RGB
            self._attr_rgb_color = kwargs[ATTR_RGB_COLOR]
            return fastcon.light_color(level, *self._attr_rgb_color)
        if ATTR_COLOR_TEMP_KELVIN in kwargs:
            self._attr_color_mode = ColorMode.COLOR_TEMP
            self._attr_color_temp_kelvin = int(kwargs[ATTR_COLOR_TEMP_KELVIN])
            return fastcon.light_color_temp(level, self._attr_color_temp_kelvin)
        if ATTR_WHITE in kwargs:
            self._attr_color_mode = ColorMode.WHITE
            return fastcon.light_white(level)
        if ATTR_BRIGHTNESS in kwargs and was_on:
            return bytes([level])  # brightness only, without the on bit (as the app does)
        return fastcon.light_on(level)

    def _was_on(self) -> bool:
        """True if a brightness-only command is enough."""
        return self._attr_is_on

    def _copy(self, source: _BrmeshBase, brightness: bool, color: bool) -> None:
        self._attr_is_on = source.is_on
        if brightness:
            self._attr_brightness = source.brightness
        if color:
            self._attr_color_mode = source.color_mode
            self._attr_rgb_color = source.rgb_color
            self._attr_color_temp_kelvin = source.color_temp_kelvin

    def mirror(self, source: _BrmeshBase, brightness: bool, color: bool) -> None:
        """Take over what a group command just set (nothing is sent)."""
        self._copy(source, brightness, color)
        self.async_write_ha_state()


class BrmeshLight(_BrmeshBase):
    def __init__(
        self, controller: BrmeshController, entry_id: str, light_id: int, name: str, color_temp: bool = False
    ) -> None:
        super().__init__(controller, f"{entry_id}_{light_id}", name, f"Address {light_id}", color_temp)
        self._light_id = light_id
        controller.lights[light_id] = self

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._controller.queue(self._light_id, self._apply_turn_on(kwargs))
        self.async_write_ha_state()
        self._controller.refresh_groups()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._attr_is_on = False
        self._controller.queue(self._light_id, fastcon.light_off())
        self.async_write_ha_state()
        self._controller.refresh_groups()


class BrmeshGroupLight(_BrmeshBase):
    """Fastcon group: one broadcast, all member bulbs change at the same moment.

    Its state follows the member lights: on as soon as one of them is on."""

    def __init__(
        self,
        controller: BrmeshController,
        entry_id: str,
        group_id: int,
        name: str,
        members: list[int],
        color_temp: bool = False,
    ) -> None:
        super().__init__(controller, f"{entry_id}_group_{group_id}", name, f"Group {group_id}", color_temp)
        self._group_id = group_id
        self._members = members
        self._attr_extra_state_attributes = {"group_id": group_id, "members": members}
        controller.groups.append(self)

    def _lights(self) -> list[BrmeshLight]:
        found = (self._controller.lights.get(lid) for lid in self._members)
        return [light for light in found if light is not None and light.hass]

    def _was_on(self) -> bool:
        # a brightness-only command does not switch on the bulbs that are still off
        lights = self._lights()
        return all(light.is_on for light in lights) if lights else self._attr_is_on

    def refresh(self) -> None:
        if not self.hass or not (lights := self._lights()):
            return
        if (first := next((light for light in lights if light.is_on), None)) is None:
            self._attr_is_on = False
        else:
            self._copy(first, True, True)
        self.async_write_ha_state()

    def _send(self, data: bytes, brightness: bool = False, color: bool = False) -> None:
        self._controller.queue_group(self._group_id, data, self._members)
        for member in self._lights():
            member.mirror(self, brightness, color)
        self.async_write_ha_state()
        self._controller.refresh_groups()

    async def async_turn_on(self, **kwargs: Any) -> None:
        color = any(key in kwargs for key in (ATTR_RGB_COLOR, ATTR_COLOR_TEMP_KELVIN, ATTR_WHITE))
        self._send(self._apply_turn_on(kwargs), brightness=True, color=color)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._attr_is_on = False
        self._send(fastcon.light_off())
