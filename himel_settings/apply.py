from __future__ import annotations

import subprocess
from pathlib import Path


def _run(cmd: list[str]) -> tuple[bool, str]:
    try:
        proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    except FileNotFoundError as exc:
        return False, str(exc)
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    msg = out or err
    return proc.returncode == 0, msg


def reload_hyprland() -> tuple[bool, str]:
    return _run(["hyprctl", "reload"])


def restart_caelestia_shell() -> tuple[bool, str]:
    # Prefer CLI restart; fall back to kill + qs if needed.
    ok, msg = _run(["caelestia", "shell", "-r", "-d"])
    if ok:
        return True, msg or "Caelestia shell restarted"
    # Fallback used when a stale instance blocks -r
    _run(["pkill", "-f", "qs -c caelestia"])
    ok2, msg2 = _run(["qs", "-c", "caelestia", "-n", "-d"])
    return ok2, msg2 or msg


def set_wallpaper(path: Path) -> tuple[bool, str]:
    return _run(["caelestia", "wallpaper", "-f", str(path)])


def apply_all(wallpaper: str | None = None) -> list[str]:
    notes: list[str] = []
    ok, msg = reload_hyprland()
    notes.append(f"Hyprland: {'ok' if ok else 'failed'}{f' — {msg}' if msg else ''}")
    ok, msg = restart_caelestia_shell()
    notes.append(f"Caelestia: {'ok' if ok else 'failed'}{f' — {msg}' if msg else ''}")
    if wallpaper:
        ok, msg = set_wallpaper(Path(wallpaper))
        notes.append(f"Wallpaper: {'ok' if ok else 'failed'}{f' — {msg}' if msg else ''}")
    return notes
