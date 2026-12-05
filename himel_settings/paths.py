from __future__ import annotations

import os
from pathlib import Path

HOME = Path.home()
CONFIG = Path(os.getenv("XDG_CONFIG_HOME", HOME / ".config"))
PICTURES = Path(os.getenv("XDG_PICTURES_DIR", HOME / "Pictures"))

CAELESTIA_DIR = CONFIG / "caelestia"
SHELL_JSON = CAELESTIA_DIR / "shell.json"
SHELL_TOKENS = CAELESTIA_DIR / "shell-tokens.json"
HYPRLAND_LUA = CONFIG / "hypr" / "hyprland.lua"
WALLPAPERS_DIR = Path(os.getenv("CAELESTIA_WALLPAPERS_DIR", PICTURES / "Wallpapers"))

APP_DIR = CONFIG / "himel-settings"
APP_PREFS = APP_DIR / "prefs.json"
STARTUP_JSON = APP_DIR / "startup.json"
STARTUP_LUA = CONFIG / "hypr" / "startup.lua"
