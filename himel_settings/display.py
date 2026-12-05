from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .paths import CONFIG

MONITORS_LUA = CONFIG / "hypr" / "monitors.lua"
MONITORS_CONF = CONFIG / "hypr" / "monitors.conf"


@dataclass
class MonitorInfo:
    name: str
    width: int
    height: int
    refresh: float
    scale: float
    modes: list[str]  # e.g. "1920x1080@60.05Hz"


def _run(cmd: list[str]) -> tuple[bool, str]:
    try:
        proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    except FileNotFoundError as exc:
        return False, str(exc)
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    return proc.returncode == 0, out or err


def list_monitors() -> list[MonitorInfo]:
    ok, out = _run(["hyprctl", "-j", "monitors"])
    if not ok:
        return []
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return []
    monitors: list[MonitorInfo] = []
    for item in data:
        modes = [str(m) for m in item.get("availableModes") or []]
        monitors.append(
            MonitorInfo(
                name=item["name"],
                width=int(item["width"]),
                height=int(item["height"]),
                refresh=float(item["refreshRate"]),
                scale=float(item.get("scale") or 1.0),
                modes=modes,
            )
        )
    return monitors


def parse_mode(mode: str) -> tuple[str, str]:
    """Return (WxH, refresh_without_Hz) from strings like 1920x1080@60.05Hz."""
    clean = mode.strip().removesuffix("Hz")
    if "@" in clean:
        res, rate = clean.split("@", 1)
        return res, rate
    return clean, ""


def current_mode_label(mon: MonitorInfo) -> str:
    target = f"{mon.width}x{mon.height}@{mon.refresh:.2f}".rstrip("0").rstrip(".")
    for mode in mon.modes:
        res, rate = parse_mode(mode)
        label = f"{res}@{rate}"
        if res == f"{mon.width}x{mon.height}" and abs(float(rate) - mon.refresh) < 0.2:
            return mode
        if label.startswith(target):
            return mode
    # Fallback synthetic
    return f"{mon.width}x{mon.height}@{mon.refresh:.2f}Hz"


def set_monitor_mode(name: str, mode: str, scale: float | None = None) -> tuple[bool, str]:
    res, rate = parse_mode(mode)
    mode_arg = f"{res}@{rate}" if rate else res
    # hyprctl: monitor=NAME,RES@RATE,POS,SCALE
    mon = next((m for m in list_monitors() if m.name == name), None)
    pos = "0x0"
    sc = scale if scale is not None else (mon.scale if mon else 1.0)
    ok, msg = _run(["hyprctl", "keyword", "monitor", f"{name},{mode_arg},{pos},{sc}"])
    if ok:
        _persist_monitors_lua(name, mode_arg, pos, sc)
    return ok, msg or f"Set {name} to {mode_arg}"


def set_monitor_scale(name: str, scale: float) -> tuple[bool, str]:
    mon = next((m for m in list_monitors() if m.name == name), None)
    if not mon:
        return False, "Monitor not found"
    mode = current_mode_label(mon)
    return set_monitor_mode(name, mode, scale=scale)


def _persist_monitors_lua(name: str, mode_arg: str, position: str, scale: float) -> None:
    """Update or create monitors.lua entry for persistence across reloads."""
    block = (
        "-- Managed by Himel Settings\n\n"
        "hl.monitor({\n"
        f'    output = "{name}",\n'
        f'    mode = "{mode_arg}",\n'
        f'    position = "{position}",\n'
        f"    scale = {scale},\n"
        "    vrr = 0\n"
        "})\n"
    )
    if not MONITORS_LUA.exists():
        MONITORS_LUA.write_text(block, encoding="utf-8")
        return

    text = MONITORS_LUA.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"hl\.monitor\(\{{\s*output\s*=\s*\"{re.escape(name)}\".*?\}}\)",
        re.DOTALL,
    )
    replacement = (
        "hl.monitor({\n"
        f'    output = "{name}",\n'
        f'    mode = "{mode_arg}",\n'
        f'    position = "{position}",\n'
        f"    scale = {scale},\n"
        "    vrr = 0\n"
        "})"
    )
    if pattern.search(text):
        MONITORS_LUA.write_text(pattern.sub(replacement, text, count=1), encoding="utf-8")
    else:
        MONITORS_LUA.write_text(text.rstrip() + "\n\n" + replacement + "\n", encoding="utf-8")

    # Keep .conf in sync if present (nwg-displays style)
    if MONITORS_CONF.exists():
        conf = (
            f"monitor={name},{mode_arg},{position},{scale}\n"
        )
        # Replace line for this output if possible
        conf_text = MONITORS_CONF.read_text(encoding="utf-8")
        conf_pat = re.compile(rf"^monitor\s*=\s*{re.escape(name)},.*$", re.MULTILINE)
        if conf_pat.search(conf_text):
            MONITORS_CONF.write_text(conf_pat.sub(conf.strip(), conf_text, count=1), encoding="utf-8")
        else:
            MONITORS_CONF.write_text(conf_text.rstrip() + "\n" + conf, encoding="utf-8")


def open_nwg_displays() -> tuple[bool, str]:
    return _run(["nwg-displays"])
