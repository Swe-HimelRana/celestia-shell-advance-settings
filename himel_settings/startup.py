from __future__ import annotations

import json
import shutil
import subprocess
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .paths import APP_DIR, STARTUP_JSON, STARTUP_LUA


@dataclass
class StartupApp:
    id: str
    name: str
    command: str
    enabled: bool = False
    description: str = ""
    # If set, used to detect/stop a running instance (pkill -f pattern)
    match: str = ""

    def match_pattern(self) -> str:
        return self.match or self.command


DEFAULT_APPS: list[StartupApp] = [
    StartupApp(
        id="caelestia",
        name="Caelestia Shell",
        command="caelestia shell -d",
        enabled=True,
        description="Desktop bar, launcher, and notifications",
        match="qs -c caelestia",
    ),
    StartupApp(
        id="polkit",
        name="Polkit Agent",
        command="/usr/lib/polkit-kde-authentication-agent-1",
        enabled=True,
        description="Password prompts for admin actions",
        match="polkit-kde-authentication-agent-1",
    ),
    StartupApp(
        id="cliphist-text",
        name="Clipboard History (text)",
        command="wl-paste --type text --watch cliphist store",
        enabled=True,
        description="Stores copied text for Super+V / clipboard picker",
        match="wl-paste --type text --watch cliphist store",
    ),
    StartupApp(
        id="cliphist-image",
        name="Clipboard History (images)",
        command="wl-paste --type image --watch cliphist store",
        enabled=True,
        description="Stores copied images in clipboard history",
        match="wl-paste --type image --watch cliphist store",
    ),
    StartupApp(
        id="nm-applet",
        name="Network Applet",
        command="nm-applet --indicator",
        enabled=False,
        description="Tray icon for Wi-Fi (optional with Caelestia)",
        match="nm-applet",
    ),
    StartupApp(
        id="hyprpaper",
        name="Hyprpaper",
        command="hyprpaper",
        enabled=False,
        description="Wallpaper daemon — usually leave off; Caelestia manages wallpapers",
        match="hyprpaper",
    ),
    StartupApp(
        id="waybar",
        name="Waybar",
        command="waybar",
        enabled=False,
        description="Status bar — conflicts with Caelestia shell",
        match="waybar",
    ),
    StartupApp(
        id="firefox",
        name="Firefox",
        command="firefox",
        enabled=False,
        description="Open Firefox on login",
        match="firefox",
    ),
    StartupApp(
        id="kitty",
        name="Kitty Terminal",
        command="kitty",
        enabled=False,
        description="Open a terminal on login",
        match="kitty",
    ),
]


def _command_available(command: str) -> bool:
    first = command.strip().split()[0] if command.strip() else ""
    if not first:
        return False
    if first.startswith("/"):
        return Path(first).exists()
    return shutil.which(first) is not None


def default_catalog() -> list[StartupApp]:
    apps = deepcopy(DEFAULT_APPS)
    # Drop entries whose binary is missing so the UI stays honest.
    return [a for a in apps if _command_available(a.command)]


def load_startup_apps() -> list[StartupApp]:
    catalog = {a.id: a for a in default_catalog()}
    if not STARTUP_JSON.exists():
        return list(catalog.values())

    try:
        raw = json.loads(STARTUP_JSON.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return list(catalog.values())

    items = raw.get("apps") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        return list(catalog.values())

    # Merge saved enabled flags (+ keep custom apps)
    result: list[StartupApp] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict) or "id" not in item:
            continue
        app_id = str(item["id"])
        seen.add(app_id)
        if app_id in catalog:
            base = catalog[app_id]
            base.enabled = bool(item.get("enabled", base.enabled))
            # Allow renaming/command override for custom-ish edits
            if item.get("command"):
                base.command = str(item["command"])
            if item.get("name"):
                base.name = str(item["name"])
            if "description" in item:
                base.description = str(item.get("description") or "")
            if item.get("match"):
                base.match = str(item["match"])
            result.append(base)
        else:
            # Custom user app
            cmd = str(item.get("command") or "")
            if not cmd:
                continue
            result.append(
                StartupApp(
                    id=app_id,
                    name=str(item.get("name") or app_id),
                    command=cmd,
                    enabled=bool(item.get("enabled", False)),
                    description=str(item.get("description") or "Custom startup command"),
                    match=str(item.get("match") or cmd),
                )
            )

    # Append any new defaults not yet in the saved file
    for app_id, app in catalog.items():
        if app_id not in seen:
            result.append(app)
    return result


def save_startup_apps(apps: list[StartupApp]) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    payload = {"apps": [asdict(a) for a in apps]}
    STARTUP_JSON.write_text(json.dumps(payload, indent=4) + "\n", encoding="utf-8")
    write_startup_lua(apps)


def _lua_escape(command: str) -> str:
    return command.replace("\\", "\\\\").replace('"', '\\"')


def write_startup_lua(apps: list[StartupApp] | None = None) -> Path:
    apps = apps if apps is not None else load_startup_apps()
    lines = [
        "-- AUTOGENERATED by Himel Settings — do not edit by hand.",
        "-- Manage toggles in Settings → Startup (Super+Shift+,).",
        "",
        'hl.on("hyprland.start", function ()',
    ]
    enabled = [a for a in apps if a.enabled and a.command.strip()]
    if not enabled:
        lines.append("  -- No startup apps enabled")
    else:
        for app in enabled:
            lines.append(f'  -- {app.name}')
            lines.append(f'  hl.exec_cmd("{_lua_escape(app.command)}")')
    lines.append("end)")
    lines.append("")
    STARTUP_LUA.parent.mkdir(parents=True, exist_ok=True)
    STARTUP_LUA.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return STARTUP_LUA


def ensure_hyprland_uses_startup(hyprland_lua: Path) -> bool:
    """Replace inline autostart block with require("startup"). Returns True if file changed."""
    if not hyprland_lua.exists():
        return False
    text = hyprland_lua.read_text(encoding="utf-8")
    if 'require("startup")' in text:
        return False

    marker = "---- AUTOSTART ----"
    env_marker = "---- ENVIRONMENT VARIABLES ----"
    if marker not in text:
        # Append require near top after monitors if possible
        insert = (
            "\n-------------------\n"
            "---- AUTOSTART ----\n"
            "-------------------\n\n"
            '-- Managed by Himel Settings → Startup\n'
            'require("startup")\n\n'
        )
        if env_marker in text:
            text = text.replace(env_marker, insert + "-------------------------------\n" + env_marker, 1)
        else:
            text += insert
        hyprland_lua.write_text(text, encoding="utf-8")
        return True

    start = text.index(marker)
    # Include the dashed line before the marker if present
    line_start = text.rfind("\n", 0, start)
    block_start = line_start + 1 if line_start != -1 else start

    if env_marker in text[start:]:
        end = text.index(env_marker, start)
        # Keep the dashed separator before ENVIRONMENT
        replacement = (
            "-------------------\n"
            "---- AUTOSTART ----\n"
            "-------------------\n\n"
            "-- Managed by Himel Settings → Startup (Super+Shift+,)\n"
            '-- Edit apps there; this file only loads ~/.config/hypr/startup.lua\n'
            'require("startup")\n\n\n\n'
            "-------------------------------\n"
        )
        text = text[:block_start] + replacement + text[end:]
    else:
        text = text[:block_start] + (
            "-------------------\n---- AUTOSTART ----\n-------------------\n\n"
            'require("startup")\n\n'
        ) + text[start + len(marker) :]

    hyprland_lua.write_text(text, encoding="utf-8")
    return True


def _run(cmd: list[str]) -> tuple[bool, str]:
    try:
        proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    except FileNotFoundError as exc:
        return False, str(exc)
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    return proc.returncode == 0, out or err


def is_running(app: StartupApp) -> bool:
    pattern = app.match_pattern()
    if not pattern:
        return False
    ok, _ = _run(["pgrep", "-f", pattern])
    return ok


def start_app(app: StartupApp) -> tuple[bool, str]:
    if not app.command.strip():
        return False, "Empty command"
    if is_running(app):
        return True, f"{app.name} already running"
    # Detach so Settings doesn't wait on long-lived processes
    try:
        subprocess.Popen(
            ["bash", "-lc", app.command],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        return False, str(exc)
    return True, f"Started {app.name}"


def stop_app(app: StartupApp) -> tuple[bool, str]:
    pattern = app.match_pattern()
    if not pattern:
        return False, "No match pattern"
    ok, msg = _run(["pkill", "-f", pattern])
    # pkill returns 1 when no process matched
    if ok or "no process found" in msg.lower() or msg == "":
        return True, f"Stopped {app.name}"
    return False, msg or f"Could not stop {app.name}"


def start_enabled(apps: list[StartupApp] | None = None) -> list[str]:
    apps = apps if apps is not None else load_startup_apps()
    notes: list[str] = []
    for app in apps:
        if not app.enabled:
            continue
        ok, msg = start_app(app)
        notes.append(("✓ " if ok else "✗ ") + msg)
    return notes


def add_custom_app(name: str, command: str, enabled: bool = True) -> list[StartupApp]:
    apps = load_startup_apps()
    slug = "".join(ch if ch.isalnum() else "-" for ch in name.strip().lower()).strip("-") or "custom"
    base = slug
    n = 2
    existing = {a.id for a in apps}
    while slug in existing:
        slug = f"{base}-{n}"
        n += 1
    apps.append(
        StartupApp(
            id=slug,
            name=name.strip() or slug,
            command=command.strip(),
            enabled=enabled,
            description="Custom startup command",
            match=command.strip(),
        )
    )
    save_startup_apps(apps)
    return apps


def remove_app(app_id: str) -> list[StartupApp]:
    apps = [a for a in load_startup_apps() if a.id != app_id]
    # Don't allow removing built-ins from disk catalog — re-add defaults that were removed
    builtin_ids = {a.id for a in DEFAULT_APPS}
    if app_id in builtin_ids:
        # Reset that builtin to disabled instead of delete
        catalog = {a.id: a for a in default_catalog()}
        if app_id in catalog:
            reset = catalog[app_id]
            reset.enabled = False
            apps.append(reset)
            # keep stable order from default + customs
            apps = _ordered(apps)
    save_startup_apps(apps)
    return apps


def _ordered(apps: list[StartupApp]) -> list[StartupApp]:
    order = {a.id: i for i, a in enumerate(DEFAULT_APPS)}
    builtins = sorted(
        [a for a in apps if a.id in order],
        key=lambda a: order.get(a.id, 999),
    )
    customs = [a for a in apps if a.id not in order]
    return builtins + customs


def ensure_startup_files(hyprland_lua: Path) -> None:
    """Idempotent bootstrap used on Settings launch / Apply."""
    apps = load_startup_apps()
    save_startup_apps(apps)
    ensure_hyprland_uses_startup(hyprland_lua)
