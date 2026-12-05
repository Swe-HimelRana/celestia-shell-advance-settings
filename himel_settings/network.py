from __future__ import annotations

import subprocess
from dataclasses import dataclass


def _run(cmd: list[str], timeout: float | None = 30) -> tuple[bool, str]:
    try:
        proc = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        return False, str(exc)
    except subprocess.TimeoutExpired:
        return False, "Command timed out"
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    return proc.returncode == 0, out or err


@dataclass
class WifiNetwork:
    in_use: bool
    ssid: str
    signal: int
    security: str
    bars: str


@dataclass
class ConnectionInfo:
    name: str
    conn_type: str
    active: bool
    device: str = ""


def wifi_radio_enabled() -> bool:
    ok, out = _run(["nmcli", "-t", "radio", "wifi"])
    return ok and out.strip().lower() == "enabled"


def set_wifi_radio(enabled: bool) -> tuple[bool, str]:
    return _run(["nmcli", "radio", "wifi", "on" if enabled else "off"])


def networking_enabled() -> bool:
    ok, out = _run(["nmcli", "-t", "networking"])
    return ok and out.strip().lower() == "enabled"


def set_networking(enabled: bool) -> tuple[bool, str]:
    return _run(["nmcli", "networking", "on" if enabled else "off"])


def connectivity() -> str:
    ok, out = _run(["nmcli", "networking", "connectivity", "check"])
    return out if ok else "unknown"


def wifi_device() -> str | None:
    ok, out = _run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device", "status"])
    if not ok:
        return None
    for line in out.splitlines():
        parts = line.split(":")
        if len(parts) >= 3 and parts[1] == "wifi":
            return parts[0]
    return None


def active_wifi_ssid() -> str | None:
    # Fast path: active connection of type wifi (no scan).
    ok, out = _run(["nmcli", "-t", "-f", "NAME,TYPE,DEVICE", "connection", "show", "--active"])
    if ok:
        for line in out.splitlines():
            parts = line.split(":")
            if len(parts) >= 2 and parts[1] in {"802-11-wireless", "wifi"}:
                return parts[0]
    return None


def list_wifi(rescan: bool = True) -> list[WifiNetwork]:
    cmd = ["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,BARS", "device", "wifi", "list"]
    if rescan:
        cmd.extend(["--rescan", "yes"])
    # Cache-only reads should stay snappy; rescans can take a while.
    ok, out = _run(cmd, timeout=60 if rescan else 8)
    if not ok:
        return []
    networks: list[WifiNetwork] = []
    seen: set[str] = set()
    for line in out.splitlines():
        parts = line.split(":")
        if len(parts) < 5:
            continue
        in_use, ssid, signal, security, bars = parts[0], parts[1], parts[2], parts[3], parts[4]
        if not ssid or ssid in seen:
            continue
        seen.add(ssid)
        try:
            sig = int(signal)
        except ValueError:
            sig = 0
        networks.append(
            WifiNetwork(
                in_use=in_use.strip() == "*",
                ssid=ssid,
                signal=sig,
                security=security,
                bars=bars,
            )
        )
    networks.sort(key=lambda n: (-int(n.in_use), -n.signal, n.ssid.lower()))
    return networks


def wifi_connect(ssid: str, password: str | None = None) -> tuple[bool, str]:
    cmd = ["nmcli", "device", "wifi", "connect", ssid]
    if password:
        cmd.extend(["password", password])
    return _run(cmd, timeout=60)


def wifi_disconnect() -> tuple[bool, str]:
    dev = wifi_device()
    if not dev:
        return False, "No Wi-Fi device"
    return _run(["nmcli", "device", "disconnect", dev])


def list_connections() -> list[ConnectionInfo]:
    ok, out = _run(["nmcli", "-t", "-f", "NAME,TYPE,DEVICE,ACTIVE", "connection", "show"])
    if not ok:
        return []
    items: list[ConnectionInfo] = []
    for line in out.splitlines():
        parts = line.split(":")
        if len(parts) < 4:
            continue
        name, ctype, device, active = parts[0], parts[1], parts[2], parts[3]
        items.append(
            ConnectionInfo(
                name=name,
                conn_type=ctype,
                active=active.lower() in {"yes", "true", "1"},
                device=device,
            )
        )
    return items


def list_vpn_connections() -> list[ConnectionInfo]:
    vpn_types = {"vpn", "wireguard", "tun"}
    return [
        c
        for c in list_connections()
        if c.conn_type in vpn_types or c.conn_type.startswith("vpn")
    ]


def connection_up(name: str) -> tuple[bool, str]:
    return _run(["nmcli", "connection", "up", name], timeout=60)


def connection_down(name: str) -> tuple[bool, str]:
    return _run(["nmcli", "connection", "down", name], timeout=30)


def hotspot_active_name() -> str | None:
    for c in list_connections():
        if c.active and c.conn_type == "802-11-wireless":
            # Detect hotspot by checking mode
            ok, out = _run(["nmcli", "-t", "-f", "802-11-wireless.mode", "connection", "show", c.name])
            if ok and "ap" in out.lower():
                return c.name
    return None


def start_hotspot(ssid: str, password: str) -> tuple[bool, str]:
    if len(password) < 8:
        return False, "Hotspot password must be at least 8 characters"
    if not ssid.strip():
        return False, "SSID required"
    # Prefer creating/updating a dedicated profile for stability
    profile = "Himel-Hotspot"
    existing = {c.name for c in list_connections()}
    if profile in existing:
        _run(["nmcli", "connection", "delete", profile])
    ok, msg = _run(
        [
            "nmcli",
            "device",
            "wifi",
            "hotspot",
            "ifname",
            wifi_device() or "wlo1",
            "ssid",
            ssid.strip(),
            "password",
            password,
            "con-name",
            profile,
        ],
        timeout=60,
    )
    return ok, msg or f"Hotspot {ssid} started"


def stop_hotspot() -> tuple[bool, str]:
    name = hotspot_active_name()
    if not name:
        # Try common profile name
        for candidate in ("Himel-Hotspot", "Hotspot"):
            ok, msg = connection_down(candidate)
            if ok:
                return True, msg
        return False, "No active hotspot"
    return connection_down(name)


def open_nm_editor() -> tuple[bool, str]:
    return _run(["nm-connection-editor"])


def network_summary() -> dict[str, str]:
    return {
        "networking": "on" if networking_enabled() else "off",
        "wifi": "on" if wifi_radio_enabled() else "off",
        "connectivity": connectivity(),
        "ssid": active_wifi_ssid() or "—",
        "device": wifi_device() or "—",
    }
