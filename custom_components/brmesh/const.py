"""Constants for the BRmesh integration."""

DOMAIN = "brmesh"

CONF_MESH_KEY = "mesh_key"
CONF_ADAPTER = "adapter"
CONF_LIGHTS = "lights"
CONF_DURATION = "duration_ms"
CONF_GROUPS = "groups"  # {"1": {"name": "Wohnzimmer", "members": [8, 9, 10]}}
CONF_ALL_GROUP = "all_group"  # entity for Fastcon group 0 (all bulbs)
CONF_COLOR_TEMP = "color_temp"  # warm/cold white temperature instead of fixed white

DEFAULT_ADAPTER = "hci0"
DEFAULT_DURATION = 500  # ms per command; 1000 verified, lower still to be tuned
ADV_INTERVAL_MS = 20
