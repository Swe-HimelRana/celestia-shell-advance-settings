from __future__ import annotations

import os
import platform
import re
import socket
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class InfoRow:
    title: str
    subtitle: str


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _run(cmd: list[str]) -> str:
    try:
        proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    except FileNotFoundError:
        return ""
    return (proc.stdout or "").strip()


def _hostnamectl_map() -> dict[str, str]:
    out = _run(["hostnamectl", "--no-ask-password"])
    data: dict[str, str] = {}
    for line in out.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        data[key.strip()] = value.strip()
    return data


def _os_pretty() -> str:
    for line in _read_text(Path("/etc/os-release")).splitlines():
        if line.startswith("PRETTY_NAME="):
            return line.split("=", 1)[1].strip().strip('"')
    return platform.system() or "Linux"


def _cpu_model() -> str:
    for line in _read_text(Path("/proc/cpuinfo")).splitlines():
        if line.lower().startswith("model name"):
            return line.split(":", 1)[1].strip()
    return platform.processor() or "Unknown"


def _cpu_counts() -> tuple[int, int]:
    logical = os.cpu_count() or 0
    cores = 0
    cpuinfo = _read_text(Path("/proc/cpuinfo"))
    # Prefer "cpu cores" from first block; fall back to unique core ids
    match = re.search(r"^cpu cores\s*:\s*(\d+)", cpuinfo, re.M)
    if match:
        cores = int(match.group(1))
    if not cores:
        cores = logical
    return cores, logical


def _mem_info() -> dict[str, int]:
    info: dict[str, int] = {}
    for line in _read_text(Path("/proc/meminfo")).splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].endswith(":"):
            try:
                info[parts[0][:-1]] = int(parts[1])  # kB
            except ValueError:
                pass
    return info


def _fmt_bytes_from_kib(kib: int) -> str:
    value = float(kib) * 1024.0
    units = ["B", "KiB", "MiB", "GiB", "TiB"]
    idx = 0
    while value >= 1024 and idx < len(units) - 1:
        value /= 1024
        idx += 1
    if idx <= 1:
        return f"{int(value)} {units[idx]}"
    return f"{value:.1f} {units[idx]}"


def _disk_usage(path: str = "/") -> tuple[str, str, str, str]:
    try:
        st = os.statvfs(path)
    except OSError:
        return "—", "—", "—", "—"
    total = st.f_frsize * st.f_blocks
    free = st.f_frsize * st.f_bavail
    used = total - free
    pct = int(round((used / total) * 100)) if total else 0

    def fmt(n: float) -> str:
        units = ["B", "KiB", "MiB", "GiB", "TiB"]
        i = 0
        while n >= 1024 and i < len(units) - 1:
            n /= 1024
            i += 1
        return f"{n:.1f} {units[i]}"

    return fmt(total), fmt(used), fmt(free), f"{pct}%"


def _uptime() -> str:
    try:
        up_seconds = float(_read_text(Path("/proc/uptime")).split()[0])
    except (OSError, IndexError, ValueError):
        return "—"
    secs = int(up_seconds)
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, _ = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    boot = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - up_seconds))
    return f"{' '.join(parts)} (since {boot})"


def _gpu_lines() -> list[str]:
    out = _run(["lspci"])
    gpus: list[str] = []
    for line in out.splitlines():
        lower = line.lower()
        if "vga compatible controller" in lower or "3d controller" in lower or "display controller" in lower:
            # "00:02.0 VGA compatible controller: Intel ..."
            if ": " in line:
                gpus.append(line.split(": ", 1)[1].strip())
            else:
                gpus.append(line.strip())
    return gpus or ["Unknown"]


def _desktop_session() -> str:
    session = os.environ.get("XDG_SESSION_TYPE") or ""
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        ver = _run(["hyprctl", "version"])
        # First line is like: "Hyprland 0.57.2 built from branch ..."
        first = ver.splitlines()[0] if ver else "Hyprland"
        short = first.split(" built ")[0].strip() or "Hyprland"
        return " · ".join(p for p in (short, session or "wayland") if p)
    parts = [
        os.environ.get("XDG_CURRENT_DESKTOP") or "",
        os.environ.get("DESKTOP_SESSION") or "",
        session,
    ]
    cleaned = [p for p in parts if p]
    return " · ".join(dict.fromkeys(cleaned)) or "—"


def _shell() -> str:
    return os.environ.get("SHELL") or "—"


def _username() -> str:
    return os.environ.get("USER") or os.environ.get("LOGNAME") or "—"


def collect() -> dict[str, list[InfoRow]]:
    hc = _hostnamectl_map()
    cores, threads = _cpu_counts()
    mem = _mem_info()
    mem_total = mem.get("MemTotal", 0)
    mem_avail = mem.get("MemAvailable", 0)
    mem_used = max(mem_total - mem_avail, 0)
    swap_total = mem.get("SwapTotal", 0)
    swap_free = mem.get("SwapFree", 0)
    swap_used = max(swap_total - swap_free, 0)
    disk_total, disk_used, disk_free, disk_pct = _disk_usage("/")

    gpus = _gpu_lines()
    gpu_rows = [InfoRow("GPU" if i == 0 else f"GPU {i + 1}", name) for i, name in enumerate(gpus)]

    return {
        "Computer": [
            InfoRow("Device", hc.get("Hardware Model") or _read_text(Path("/sys/class/dmi/id/product_name")) or "—"),
            InfoRow("Vendor", hc.get("Hardware Vendor") or _read_text(Path("/sys/class/dmi/id/sys_vendor")) or "—"),
            InfoRow("Chassis", (hc.get("Chassis") or "—").split()[0]),
            InfoRow("Hostname", hc.get("Static hostname") or socket.gethostname()),
            InfoRow("User", _username()),
        ],
        "Operating System": [
            InfoRow("OS", hc.get("Operating System") or _os_pretty()),
            InfoRow("Kernel", hc.get("Kernel") or f"Linux {platform.release()}"),
            InfoRow("Architecture", hc.get("Architecture") or platform.machine()),
            InfoRow("Firmware", hc.get("Firmware Version") or _read_text(Path("/sys/class/dmi/id/bios_version")) or "—"),
            InfoRow("Desktop", _desktop_session()),
            InfoRow("Shell", _shell()),
            InfoRow("Uptime", _uptime()),
        ],
        "Processor": [
            InfoRow("CPU", _cpu_model()),
            InfoRow("Cores / Threads", f"{cores} cores · {threads} threads"),
        ],
        "Memory": [
            InfoRow(
                "RAM",
                f"{_fmt_bytes_from_kib(mem_used)} used · {_fmt_bytes_from_kib(mem_avail)} available · {_fmt_bytes_from_kib(mem_total)} total",
            ),
            InfoRow(
                "Swap",
                (
                    f"{_fmt_bytes_from_kib(swap_used)} used · {_fmt_bytes_from_kib(swap_total)} total"
                    if swap_total
                    else "None"
                ),
            ),
        ],
        "Storage": [
            InfoRow("Root (/)", f"{disk_used} used · {disk_free} free · {disk_total} total ({disk_pct})"),
        ],
        "Graphics": gpu_rows,
    }
