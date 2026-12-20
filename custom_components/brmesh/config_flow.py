"""Config flow: mesh key + list of lights ("address: name" per line)."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import NumberSelector, NumberSelectorConfig, TextSelector, TextSelectorConfig

from . import fastcon
from .discovery import FastconCollector
from .const import (
    CONF_ADAPTER,
    CONF_ALL_GROUP,
    CONF_COLOR_TEMP,
    CONF_DURATION,
    CONF_GROUPS,
    CONF_LIGHTS,
    CONF_MESH_KEY,
    DEFAULT_ADAPTER,
    DEFAULT_DURATION,
    DOMAIN,
)

LIGHTS_SELECTOR = TextSelector(TextSelectorConfig(multiline=True))
DURATION_SELECTOR = NumberSelector(NumberSelectorConfig(min=50, max=3000, step=10, unit_of_measurement="ms"))


def parse_lights(text: str) -> dict[str, str]:
    """'1: Küche 1' (or '1 Küche 1') per line -> {'1': 'Küche 1'}."""
    lights: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        m = re.fullmatch(r"\s*(\d{1,3})\s*[:=,;]?\s*(.*?)\s*", line)
        if not m or not 1 <= int(m.group(1)) <= 255:
            raise ValueError(line)
        lights[str(int(m.group(1)))] = m.group(2) or f"BRmesh {m.group(1)}"
    if not lights:
        raise ValueError("empty")
    return lights


def parse_groups(text: str) -> dict[str, dict]:
    """'1: Wohnzimmer = 8, 9, 10' per line; group numbers 1-192 (193-255 reserved by the app)."""
    groups: dict[str, dict] = {}
    taken: set[int] = set()  # a bulb stores only one group number
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        m = re.fullmatch(r"\s*(\d{1,3})\s*:\s*(.+?)\s*=\s*([\d,;\s]+)", line)
        if not m or not 1 <= int(m.group(1)) <= 192:
            raise ValueError(line)
        members = sorted({int(x) for x in re.split(r"[,;\s]+", m.group(3).strip()) if x})
        if not members or any(not 1 <= x <= 255 for x in members):
            raise ValueError(line)
        if str(int(m.group(1))) in groups or taken.intersection(members):
            raise ValueError(line)
        taken.update(members)
        groups[str(int(m.group(1)))] = {"name": m.group(2), "members": members}
    return groups


def suggest_groups(lights: dict[str, str]) -> dict[str, dict]:
    """Group lights by name without trailing numbers ('Küche 1', 'Küche 2' -> 'Küche')."""
    by_room: dict[str, list[int]] = {}
    for lid, name in sorted(lights.items(), key=lambda kv: int(kv[0])):
        room = re.sub(r"[\s_-]*\d+$", "", name).strip() or name
        by_room.setdefault(room, []).append(int(lid))
    rooms = [(room, ids) for room, ids in by_room.items() if len(ids) > 1]
    return {str(i): {"name": room, "members": ids} for i, (room, ids) in enumerate(rooms, start=1)}


def groups_to_text(groups: dict[str, dict]) -> str:
    return "\n".join(
        f"{k}: {v['name']} = {', '.join(map(str, v['members']))}"
        for k, v in sorted(groups.items(), key=lambda kv: int(kv[0]))
    )


def lights_to_text(lights: dict[str, str]) -> str:
    return "\n".join(f"{k}: {v}" for k, v in sorted(lights.items(), key=lambda kv: int(kv[0])))


class BrmeshConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._collector = FastconCollector()
        self._defaults: dict[str, str] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=["listen", "manual"])

    async def async_step_listen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Pick up the mesh key and light addresses from the BRmesh app's packets."""
        self._collector.async_start(self.hass)
        errors: dict[str, str] = {}
        key = self._collector.key
        lights, _groups = self._collector.lights_and_groups()
        if user_input is not None:
            if key is None:
                errors["base"] = "nothing_heard"
            else:
                self._collector.async_stop()
                self._defaults = {
                    CONF_MESH_KEY: key.hex(),
                    CONF_LIGHTS: "\n".join(f"{lid}: BRmesh {lid}" for lid in lights),
                }
                return await self.async_step_manual()
        return self.async_show_form(
            step_id="listen",
            data_schema=vol.Schema({}),
            errors=errors,
            description_placeholders={
                "packets": str(self._collector.packets),
                "key": "✓" if key else "–",
                "lights": ", ".join(map(str, lights)) or "–",
            },
        )

    def async_remove(self) -> None:
        self._collector.async_stop()

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                key = fastcon.parse_mesh_key(user_input[CONF_MESH_KEY]).hex()
            except ValueError:
                errors[CONF_MESH_KEY] = "invalid_key"
            try:
                lights = parse_lights(user_input[CONF_LIGHTS])
            except ValueError:
                errors[CONF_LIGHTS] = "invalid_lights"
            if not errors:
                await self.async_set_unique_id(key)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="BRmesh",
                    data={CONF_MESH_KEY: key, CONF_ADAPTER: user_input[CONF_ADAPTER]},
                    options={CONF_LIGHTS: lights, CONF_DURATION: DEFAULT_DURATION},
                )
        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_MESH_KEY, default=self._defaults.get(CONF_MESH_KEY, vol.UNDEFINED)): str,
                    vol.Required(CONF_LIGHTS, default=self._defaults.get(CONF_LIGHTS, vol.UNDEFINED)): LIGHTS_SELECTOR,
                    vol.Required(CONF_ADAPTER, default=DEFAULT_ADAPTER): str,
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return BrmeshOptionsFlow()


class BrmeshOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                lights = parse_lights(user_input[CONF_LIGHTS])
            except ValueError:
                errors[CONF_LIGHTS] = "invalid_lights"
            try:
                groups = parse_groups(user_input.get(CONF_GROUPS, ""))
            except ValueError:
                errors[CONF_GROUPS] = "invalid_groups"
            if not errors:
                return self.async_create_entry(
                    data={
                        CONF_LIGHTS: lights,
                        CONF_GROUPS: groups,
                        CONF_ALL_GROUP: user_input[CONF_ALL_GROUP],
                        CONF_COLOR_TEMP: user_input[CONF_COLOR_TEMP],
                        CONF_DURATION: int(user_input[CONF_DURATION]),
                    }
                )
        opts = self.config_entry.options
        # suggest rooms only until groups were saved once; an emptied field stays empty
        groups = opts[CONF_GROUPS] if CONF_GROUPS in opts else suggest_groups(opts.get(CONF_LIGHTS, {}))
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_LIGHTS, default=lights_to_text(opts.get(CONF_LIGHTS, {}))): LIGHTS_SELECTOR,
                    vol.Optional(CONF_GROUPS, description={"suggested_value": groups_to_text(groups)}): LIGHTS_SELECTOR,
                    vol.Required(CONF_ALL_GROUP, default=opts.get(CONF_ALL_GROUP, True)): bool,
                    vol.Required(CONF_COLOR_TEMP, default=opts.get(CONF_COLOR_TEMP, False)): bool,
                    vol.Required(CONF_DURATION, default=opts.get(CONF_DURATION, DEFAULT_DURATION)): DURATION_SELECTOR,
                }
            ),
            errors=errors,
        )
