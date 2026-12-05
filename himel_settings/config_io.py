from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .paths import HYPRLAND_LUA, SHELL_JSON, SHELL_TOKENS, WALLPAPERS_DIR


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")


def _deep_get(data: dict[str, Any], *keys: str, default: Any = None) -> Any:
    cur: Any = data
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def _deep_set(data: dict[str, Any], keys: tuple[str, ...], value: Any) -> None:
    cur = data
    for key in keys[:-1]:
        nxt = cur.get(key)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[key] = nxt
        cur = nxt
    cur[keys[-1]] = value


_HYPR_INT_RE = {
    "gaps_in": re.compile(r"(gaps_in\s*=\s*)(\d+)"),
    "gaps_out": re.compile(r"(gaps_out\s*=\s*)(\d+)"),
    "border_size": re.compile(r"(border_size\s*=\s*)(\d+)"),
}


def _read_hypr_int(text: str, key: str, default: int) -> int:
    match = _HYPR_INT_RE[key].search(text)
    return int(match.group(2)) if match else default


def _write_hypr_int(text: str, key: str, value: int) -> str:
    pattern = _HYPR_INT_RE[key]
    if pattern.search(text):
        return pattern.sub(rf"\g<1>{value}", text, count=1)
    return text


@dataclass
class SettingsModel:
    gaps_in: int = 4
    gaps_out: int = 8
    border_size: int = 2

    border_thickness: int = 10
    border_rounding: int = 16
    bar_inner_width: int = 48

    padding_scale: float = 0.8
    spacing_scale: float = 0.8
    font_scale: float = 0.92

    launcher_max_shown: int = 5
    show_media: bool = False
    weather_units: str = "Celsius"

    wallpaper: str = ""
    dirty: bool = field(default=False, repr=False)

    @classmethod
    def load(cls) -> SettingsModel:
        shell = _read_json(SHELL_JSON)
        tokens = _read_json(SHELL_TOKENS)
        hypr_text = HYPRLAND_LUA.read_text(encoding="utf-8") if HYPRLAND_LUA.exists() else ""

        units = _deep_get(shell, "services", "weatherUnits", default="Celsius")
        if units not in ("Celsius", "Fahrenheit"):
            units = "Celsius"

        return cls(
            gaps_in=_read_hypr_int(hypr_text, "gaps_in", 4),
            gaps_out=_read_hypr_int(hypr_text, "gaps_out", 8),
            border_size=_read_hypr_int(hypr_text, "border_size", 2),
            border_thickness=int(_deep_get(shell, "border", "thickness", default=10)),
            border_rounding=int(_deep_get(shell, "border", "rounding", default=16)),
            bar_inner_width=int(_deep_get(tokens, "sizes", "bar", "innerWidth", default=48)),
            padding_scale=float(_deep_get(shell, "appearance", "padding", "scale", default=0.8)),
            spacing_scale=float(_deep_get(shell, "appearance", "spacing", "scale", default=0.8)),
            font_scale=float(_deep_get(shell, "appearance", "font", "scale", default=0.92)),
            launcher_max_shown=int(_deep_get(shell, "launcher", "maxShown", default=5)),
            show_media=bool(_deep_get(shell, "dashboard", "showMedia", default=False)),
            weather_units=str(units),
            wallpaper=_current_wallpaper(),
        )

    def save(self) -> None:
        shell = _read_json(SHELL_JSON)
        tokens = _read_json(SHELL_TOKENS)

        _deep_set(shell, ("border", "thickness"), int(self.border_thickness))
        _deep_set(shell, ("border", "rounding"), int(self.border_rounding))
        _deep_set(shell, ("appearance", "padding", "scale"), float(self.padding_scale))
        _deep_set(shell, ("appearance", "spacing", "scale"), float(self.spacing_scale))
        _deep_set(shell, ("appearance", "font", "scale"), float(self.font_scale))
        _deep_set(shell, ("launcher", "maxShown"), int(self.launcher_max_shown))
        _deep_set(shell, ("dashboard", "showMedia"), bool(self.show_media))
        _deep_set(shell, ("services", "weatherUnits"), self.weather_units)

        _deep_set(tokens, ("sizes", "bar", "innerWidth"), int(self.bar_inner_width))

        _write_json(SHELL_JSON, shell)
        _write_json(SHELL_TOKENS, tokens)

        if HYPRLAND_LUA.exists():
            text = HYPRLAND_LUA.read_text(encoding="utf-8")
            text = _write_hypr_int(text, "gaps_in", int(self.gaps_in))
            text = _write_hypr_int(text, "gaps_out", int(self.gaps_out))
            text = _write_hypr_int(text, "border_size", int(self.border_size))
            HYPRLAND_LUA.write_text(text, encoding="utf-8")

        self.dirty = False

    def as_snapshot(self) -> SettingsModel:
        return deepcopy(self)


def _current_wallpaper() -> str:
    path_file = Path.home() / ".local/state/caelestia/wallpaper/path.txt"
    if path_file.exists():
        return path_file.read_text(encoding="utf-8").strip()
    return ""


def list_wallpapers() -> list[Path]:
    if not WALLPAPERS_DIR.exists():
        return []
    exts = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
    files = [p for p in WALLPAPERS_DIR.iterdir() if p.is_file() and p.suffix.lower() in exts]
    return sorted(files, key=lambda p: p.name.lower())
