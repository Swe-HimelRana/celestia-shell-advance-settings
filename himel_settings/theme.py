from __future__ import annotations

import json
from typing import Literal

import gi

gi.require_version("Adw", "1")
from gi.repository import Adw

from .paths import APP_DIR, APP_PREFS

ThemeName = Literal["system", "light", "dark"]

_THEME_TO_SCHEME = {
    "system": Adw.ColorScheme.DEFAULT,
    "light": Adw.ColorScheme.FORCE_LIGHT,
    "dark": Adw.ColorScheme.FORCE_DARK,
}


def load_theme() -> ThemeName:
    if not APP_PREFS.exists():
        return "system"
    try:
        data = json.loads(APP_PREFS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "system"
    theme = data.get("theme", "system")
    return theme if theme in _THEME_TO_SCHEME else "system"


def save_theme(theme: ThemeName) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    data = {}
    if APP_PREFS.exists():
        try:
            data = json.loads(APP_PREFS.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
    data["theme"] = theme
    APP_PREFS.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def apply_theme(theme: ThemeName) -> None:
    Adw.StyleManager.get_default().set_color_scheme(_THEME_TO_SCHEME[theme])
