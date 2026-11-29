"""BRmesh (Broadlink Fastcon) lights via the local Bluetooth adapter."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
import homeassistant.helpers.config_validation as cv

from . import fastcon
from .const import CONF_ADAPTER, CONF_DURATION, CONF_GROUPS, CONF_LIGHTS, CONF_MESH_KEY, DEFAULT_ADAPTER, DEFAULT_DURATION, DOMAIN
from .controller import BrmeshController

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.LIGHT]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    async def assign_groups(call: ServiceCall) -> None:
        """Write each configured group number into its member bulbs (one-off setup)."""
        count = 0
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            count += entry.runtime_data.sync_groups(desired_groups(entry), force=True)
        _LOGGER.info("assign_groups: writing the group number into %s bulbs", count)

    hass.services.async_register(DOMAIN, "assign_groups", assign_groups)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    controller = BrmeshController(
        hass,
        entry.entry_id,
        fastcon.parse_mesh_key(entry.data[CONF_MESH_KEY]),
        entry.data.get(CONF_ADAPTER, DEFAULT_ADAPTER),
        entry.options.get(CONF_DURATION, DEFAULT_DURATION),
    )
    await controller.async_start()
    entry.runtime_data = controller
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Write group numbers into the bulbs whose group changed since the last setup
    if count := controller.sync_groups(desired_groups(entry)):
        _LOGGER.info("Writing the group number into %s bulbs", count)
    return True


def desired_groups(entry: ConfigEntry) -> dict[int, int]:
    """light_id -> configured Fastcon group number (only configured lights)."""
    lights = entry.options.get(CONF_LIGHTS, {})
    return {
        int(m): int(gid)
        for gid, group in entry.options.get(CONF_GROUPS, {}).items()
        for m in group["members"]
        if str(m) in lights
    }


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.async_stop()
    return ok


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
