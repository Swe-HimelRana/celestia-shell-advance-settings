from __future__ import annotations

import threading
from collections.abc import Callable

from gi.repository import Adw, GLib, Gtk

from . import cron as cron_api
from . import display as display_api
from . import network as net_api
from . import startup as startup_api
from . import system_info as sysinfo_api
from .cron import CronJob
from .network import WifiNetwork
from .paths import HYPRLAND_LUA
from .startup import StartupApp


class SystemPages:
    """Builds Display / Wi-Fi / Network / Hotspot / VPN / Startup / Cron pages."""

    def __init__(self, window, toast: Callable[[str], None]) -> None:
        self.win = window
        self.toast = toast
        self._wifi_list: Gtk.ListBox | None = None
        self._vpn_list: Gtk.ListBox | None = None
        self._mode_row: Adw.ComboRow | None = None
        self._scale_row: Adw.SpinRow | None = None
        self._net_status: Adw.ActionRow | None = None
        self._hotspot_ssid: Adw.EntryRow | None = None
        self._hotspot_pass: Adw.PasswordEntryRow | None = None
        self._hotspot_status: Adw.ActionRow | None = None
        self._startup_apps: list[StartupApp] = []
        self._startup_rows: list[Adw.ActionRow] = []
        self._startup_group: Adw.PreferencesGroup | None = None
        self._custom_name: Adw.EntryRow | None = None
        self._custom_cmd: Adw.EntryRow | None = None
        self._cron_jobs: list[CronJob] = []
        self._cron_rows: list[Adw.ActionRow] = []
        self._cron_group: Adw.PreferencesGroup | None = None
        self._cron_status: Adw.ActionRow | None = None
        self._cron_preset: Adw.ComboRow | None = None
        self._cron_minute: Adw.EntryRow | None = None
        self._cron_hour: Adw.EntryRow | None = None
        self._cron_dom: Adw.EntryRow | None = None
        self._cron_month: Adw.EntryRow | None = None
        self._cron_dow: Adw.EntryRow | None = None
        self._cron_command: Adw.EntryRow | None = None
        self._cron_comment: Adw.EntryRow | None = None
        self._sys_groups: dict[str, Adw.PreferencesGroup] = {}
        self._sys_rows: dict[str, list[Adw.ActionRow]] = {}

    def page_shell(self, *groups: Adw.PreferencesGroup) -> Gtk.Widget:
        page = Adw.PreferencesPage()
        page.add_css_class("macos-card-wrap")
        for group in groups:
            page.add(group)
        clamp = Adw.Clamp(child=page, maximum_size=720, tightening_threshold=480)
        clamp.set_margin_bottom(20)
        clamp.set_hexpand(True)
        return clamp

    # ── Display ──────────────────────────────────────────────
    def build_display(self) -> Gtk.Widget:
        monitors = display_api.list_monitors()
        mon = monitors[0] if monitors else None

        info = Adw.PreferencesGroup(title="Built-in Display")
        if mon is None:
            info.add(Adw.ActionRow(title="No monitor detected"))
            return self.page_shell(info)

        self._monitor_name = mon.name
        info.add(Adw.ActionRow(title="Monitor", subtitle=mon.name))

        modes = mon.modes or [display_api.current_mode_label(mon)]
        mode_row = Adw.ComboRow(title="Resolution / Refresh")
        mode_row.set_title_lines(1)
        mode_row.set_model(Gtk.StringList.new(modes))
        current = display_api.current_mode_label(mon)
        try:
            mode_row.set_selected(modes.index(current))
        except ValueError:
            # match loosely by refresh
            selected = 0
            for i, mode in enumerate(modes):
                _res, rate = display_api.parse_mode(mode)
                try:
                    if abs(float(rate) - mon.refresh) < 0.2:
                        selected = i
                        break
                except ValueError:
                    pass
            mode_row.set_selected(selected)
        mode_row.connect("notify::selected", self._on_mode_selected)
        self._mode_row = mode_row
        info.add(mode_row)

        # Explicit framerate helper when multiple rates share resolution
        rates = []
        for mode in modes:
            _res, rate = display_api.parse_mode(mode)
            if rate and rate not in rates:
                rates.append(rate)
        if len(rates) > 1:
            rate_row = Adw.ComboRow(title="Framerate")
            labels = [f"{r} Hz" for r in rates]
            rate_row.set_model(Gtk.StringList.new(labels))
            # select current
            cur_idx = 0
            for i, r in enumerate(rates):
                try:
                    if abs(float(r) - mon.refresh) < 0.2:
                        cur_idx = i
                        break
                except ValueError:
                    pass
            rate_row.set_selected(cur_idx)
            rate_row.connect("notify::selected", self._on_rate_selected)
            self._rate_row = rate_row
            self._rate_values = rates
            info.add(rate_row)

        adj = Gtk.Adjustment(value=mon.scale, lower=0.5, upper=3.0, step_increment=0.25, page_increment=0.5)
        scale_row = Adw.SpinRow(adjustment=adj, title="Scale", digits=2)
        scale_row.connect("changed", self._on_scale_changed)
        self._scale_row = scale_row
        info.add(scale_row)

        tip = Adw.PreferencesGroup(title="Advanced")
        tip.add(
            Adw.ActionRow(
                title="Use nwg-displays for multi-monitor layout",
                subtitle="Super+Shift+D also opens it",
            )
        )
        return self.page_shell(info, tip)

    def _on_mode_selected(self, row: Adw.ComboRow, _pspec) -> None:
        item = row.get_selected_item()
        if item is None:
            return
        mode = item.get_string()
        scale = self._scale_row.get_value() if self._scale_row else 1.0
        ok, msg = display_api.set_monitor_mode(self._monitor_name, mode, scale=scale)
        self.toast(msg if ok else f"Failed: {msg}")

    def _on_rate_selected(self, row: Adw.ComboRow, _pspec) -> None:
        idx = row.get_selected()
        if idx < 0 or not hasattr(self, "_rate_values"):
            return
        rate = self._rate_values[idx]
        # Pick a mode with this refresh
        monitors = display_api.list_monitors()
        mon = next((m for m in monitors if m.name == self._monitor_name), None)
        if not mon:
            return
        target = None
        for mode in mon.modes:
            _res, r = display_api.parse_mode(mode)
            if r == rate:
                target = mode
                break
        if not target:
            return
        scale = self._scale_row.get_value() if self._scale_row else 1.0
        ok, msg = display_api.set_monitor_mode(self._monitor_name, target, scale=scale)
        self.toast(msg if ok else f"Failed: {msg}")
        # sync mode combo
        if self._mode_row is not None:
            model = self._mode_row.get_model()
            if model:
                for i in range(model.get_n_items()):
                    if model.get_string(i) == target:
                        self._mode_row.set_selected(i)
                        break

    def _on_scale_changed(self, row: Adw.SpinRow) -> None:
        # debounce with timeout to avoid spam while spinning
        if getattr(self, "_scale_src", 0):
            GLib.source_remove(self._scale_src)
        self._scale_src = GLib.timeout_add(400, self._apply_scale)

    def _apply_scale(self) -> bool:
        self._scale_src = 0
        if not self._scale_row:
            return False
        ok, msg = display_api.set_monitor_scale(self._monitor_name, float(self._scale_row.get_value()))
        self.toast(msg if ok else f"Failed: {msg}")
        return False

    def open_advanced_display(self) -> None:
        ok, msg = display_api.open_nwg_displays()
        if not ok:
            self.toast(f"Could not open nwg-displays: {msg}")

    # ── Wi-Fi ────────────────────────────────────────────────
    def build_wifi(self) -> Gtk.Widget:
        top = Adw.PreferencesGroup(title="Wi-Fi")
        wifi_switch = Adw.SwitchRow(title="Wi-Fi")
        wifi_switch.set_active(net_api.wifi_radio_enabled())
        wifi_switch.connect("notify::active", self._on_wifi_toggle)
        self._wifi_switch = wifi_switch
        top.add(wifi_switch)

        status = Adw.ActionRow(title="Connected to", subtitle=net_api.active_wifi_ssid() or "Not connected")
        self._wifi_status = status
        top.add(status)

        actions = Adw.PreferencesGroup()
        disconnect = Adw.ButtonRow(title="Disconnect")
        disconnect.connect("activated", lambda *_: self._wifi_disconnect())
        actions.add(disconnect)

        nets = Adw.PreferencesGroup(title="Networks")
        self._wifi_group = nets
        self._wifi_rows = []
        self._wifi_scan_gen = 0
        self._wifi_scanning = False
        # Don't scan on the UI thread during page build — show placeholder only.
        loading = Adw.ActionRow(title="Scanning for networks…", subtitle="This may take a moment")
        nets.add(loading)
        self._wifi_rows.append(loading)

        return self.page_shell(top, actions, nets)

    def refresh_wifi(self, rescan: bool = True) -> None:
        """Refresh Wi-Fi list off the UI thread so the window stays responsive."""
        group = getattr(self, "_wifi_group", None)
        if group is None:
            return

        if hasattr(self, "_wifi_status"):
            self._wifi_status.set_subtitle(net_api.active_wifi_ssid() or "Not connected")
        if hasattr(self, "_wifi_switch"):
            self._wifi_switch.set_active(net_api.wifi_radio_enabled())

        if self._wifi_scanning and rescan:
            # Already scanning; don't stack nmcli rescans.
            return

        # Immediate cached list (no rescan) keeps the tab usable.
        if not rescan:
            self._populate_wifi_rows(net_api.list_wifi(rescan=False))
            return

        self._wifi_scanning = True
        self._wifi_scan_gen += 1
        gen = self._wifi_scan_gen

        for row in list(self._wifi_rows):
            group.remove(row)
        self._wifi_rows = []
        loading = Adw.ActionRow(title="Scanning for networks…", subtitle="Please wait")
        group.add(loading)
        self._wifi_rows.append(loading)

        def work() -> None:
            networks = net_api.list_wifi(rescan=True)

            def done() -> bool:
                if gen != self._wifi_scan_gen:
                    return False
                self._wifi_scanning = False
                self._populate_wifi_rows(networks)
                return False

            GLib.idle_add(done)

        threading.Thread(target=work, daemon=True).start()

    def _populate_wifi_rows(self, networks: list[WifiNetwork]) -> None:
        group = getattr(self, "_wifi_group", None)
        if group is None:
            return
        for row in list(getattr(self, "_wifi_rows", [])):
            group.remove(row)
        self._wifi_rows = []

        if not networks:
            row = Adw.ActionRow(title="No networks found", subtitle="Try Refresh")
            group.add(row)
            self._wifi_rows.append(row)
            return

        for net in networks[:30]:
            title = f"{net.ssid}  ✓" if net.in_use else net.ssid
            row = Adw.ActionRow(
                title=title,
                subtitle=f"Signal {net.signal}% · {net.security or 'Open'}",
            )
            row.set_activatable(True)
            icon = Gtk.Image.new_from_icon_name("network-wireless-symbolic")
            row.add_prefix(icon)
            row.connect("activated", self._on_wifi_row, net.ssid, net.security, net.in_use)
            group.add(row)
            self._wifi_rows.append(row)

    def _on_wifi_toggle(self, row: Adw.SwitchRow, _pspec) -> None:
        enabled = row.get_active()

        def work() -> None:
            ok, msg = net_api.set_wifi_radio(enabled)

            def done() -> bool:
                self.toast("Wi-Fi on" if enabled and ok else (msg if not ok else "Wi-Fi off"))
                if enabled and ok:
                    self.refresh_wifi(rescan=True)
                return False

            GLib.idle_add(done)

        threading.Thread(target=work, daemon=True).start()

    def _wifi_disconnect(self) -> None:
        def work() -> None:
            ok, msg = net_api.wifi_disconnect()

            def done() -> bool:
                self.toast(msg if ok else f"Failed: {msg}")
                self.refresh_wifi(rescan=False)
                return False

            GLib.idle_add(done)

        threading.Thread(target=work, daemon=True).start()

    def _on_wifi_row(self, _row, ssid: str, security: str, in_use: bool) -> None:
        if in_use:
            self.toast(f"Already connected to {ssid}")
            return
        if security and security.upper() not in {"", "--", "NONE"}:
            self._ask_wifi_password(ssid)
        else:
            self._connect_wifi(ssid, None)

    def _ask_wifi_password(self, ssid: str) -> None:
        dialog = Adw.AlertDialog(
            heading=f"Join “{ssid}”",
            body="Enter the Wi-Fi password.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("connect", "Join")
        dialog.set_response_appearance("connect", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("connect")
        dialog.set_close_response("cancel")

        entry = Adw.PasswordEntryRow(title="Password")
        # AlertDialog extra child
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(8)
        box.append(entry)
        dialog.set_extra_child(box)

        def on_response(dlg, response: str) -> None:
            if response != "connect":
                return
            password = entry.get_text()
            self._connect_wifi(ssid, password)

        dialog.connect("response", on_response)
        dialog.present(self.win)

    def _connect_wifi(self, ssid: str, password: str | None) -> None:
        self.toast(f"Connecting to {ssid}…")

        def work() -> None:
            ok, msg = net_api.wifi_connect(ssid, password)

            def done() -> bool:
                self.toast(f"Connected to {ssid}" if ok else f"Failed: {msg}")
                self.refresh_wifi(rescan=False)
                return False

            GLib.idle_add(done)

        threading.Thread(target=work, daemon=True).start()

    # ── Network ──────────────────────────────────────────────
    def build_network(self) -> Gtk.Widget:
        summary = net_api.network_summary()
        group = Adw.PreferencesGroup(title="Status")
        net_switch = Adw.SwitchRow(title="Networking")
        net_switch.set_active(net_api.networking_enabled())
        net_switch.connect("notify::active", self._on_networking_toggle)
        group.add(net_switch)

        self._net_status = Adw.ActionRow(
            title="Connectivity",
            subtitle=f"{summary['connectivity']} · device {summary['device']}",
        )
        group.add(self._net_status)
        group.add(Adw.ActionRow(title="Wi-Fi network", subtitle=summary["ssid"]))

        actions = Adw.PreferencesGroup(title="Tools")
        refresh = Adw.ButtonRow(title="Refresh Status")
        refresh.connect("activated", lambda *_: self.refresh_network())
        actions.add(refresh)
        editor = Adw.ButtonRow(title="Open Network Connection Editor")
        editor.connect("activated", lambda *_: self._open_editor())
        actions.add(editor)
        return self.page_shell(group, actions)

    def refresh_network(self, quiet: bool = False) -> None:
        summary = net_api.network_summary()
        if self._net_status:
            self._net_status.set_subtitle(f"{summary['connectivity']} · device {summary['device']}")
        if not quiet:
            self.toast("Network status updated")

    def _on_networking_toggle(self, row: Adw.SwitchRow, _pspec) -> None:
        ok, msg = net_api.set_networking(row.get_active())
        self.toast("Networking on" if row.get_active() and ok else (msg if not ok else "Networking off"))

    def _open_editor(self) -> None:
        ok, msg = net_api.open_nm_editor()
        if not ok:
            self.toast(f"Install/open nm-connection-editor failed: {msg}")

    # ── Hotspot ──────────────────────────────────────────────
    def build_hotspot(self) -> Gtk.Widget:
        group = Adw.PreferencesGroup(title="Personal Hotspot")
        active = net_api.hotspot_active_name()
        self._hotspot_status = Adw.ActionRow(
            title="Status",
            subtitle="On" if active else "Off",
        )
        group.add(self._hotspot_status)

        self._hotspot_ssid = Adw.EntryRow(title="Name")
        self._hotspot_ssid.set_text("Himel-Hotspot")
        group.add(self._hotspot_ssid)

        self._hotspot_pass = Adw.PasswordEntryRow(title="Password")
        self._hotspot_pass.set_text("")
        group.add(self._hotspot_pass)

        actions = Adw.PreferencesGroup()
        start = Adw.ButtonRow(title="Turn On Hotspot")
        start.connect("activated", lambda *_: self._start_hotspot())
        actions.add(start)
        stop = Adw.ButtonRow(title="Turn Off Hotspot")
        stop.connect("activated", lambda *_: self._stop_hotspot())
        actions.add(stop)

        note = Adw.PreferencesGroup(
            title="Note",
            description="Turning on hotspot usually disconnects client Wi-Fi on the same radio.",
        )
        return self.page_shell(group, actions, note)

    def _start_hotspot(self) -> None:
        ssid = self._hotspot_ssid.get_text() if self._hotspot_ssid else "Himel-Hotspot"
        password = self._hotspot_pass.get_text() if self._hotspot_pass else ""
        ok, msg = net_api.start_hotspot(ssid, password)
        if self._hotspot_status:
            self._hotspot_status.set_subtitle("On" if ok else "Off")
        self.toast(msg if ok else f"Failed: {msg}")

    def _stop_hotspot(self) -> None:
        ok, msg = net_api.stop_hotspot()
        if self._hotspot_status:
            self._hotspot_status.set_subtitle("Off" if ok else self._hotspot_status.get_subtitle())
        self.toast(msg if ok else f"Failed: {msg}")

    # ── VPN ──────────────────────────────────────────────────
    def build_vpn(self) -> Gtk.Widget:
        group = Adw.PreferencesGroup(title="VPN Connections")
        self._vpn_group = group
        self.refresh_vpn()

        actions = Adw.PreferencesGroup(title="Manage")
        editor = Adw.ButtonRow(title="Open Connection Editor")
        editor.connect("activated", lambda *_: self._open_editor())
        actions.add(editor)
        refresh = Adw.ButtonRow(title="Refresh")
        refresh.connect("activated", lambda *_: self.refresh_vpn())
        actions.add(refresh)

        tip = Adw.PreferencesGroup(
            description="Add WireGuard/OpenVPN profiles in the connection editor, then connect here.",
        )
        return self.page_shell(group, actions, tip)

    def refresh_vpn(self) -> None:
        group = getattr(self, "_vpn_group", None)
        if group is None:
            return
        for row in getattr(self, "_vpn_rows", []):
            group.remove(row)
        self._vpn_rows = []

        vpns = net_api.list_vpn_connections()
        if not vpns:
            row = Adw.ActionRow(
                title="No VPN profiles found",
                subtitle="Add one with the connection editor",
            )
            group.add(row)
            self._vpn_rows.append(row)
            return

        for vpn in vpns:
            row = Adw.ActionRow(
                title=vpn.name,
                subtitle=f"{vpn.conn_type} · {'Connected' if vpn.active else 'Disconnected'}",
            )
            if vpn.active:
                btn = Gtk.Button(label="Disconnect")
                btn.connect("clicked", lambda _b, n=vpn.name: self._vpn_toggle(n, False))
            else:
                btn = Gtk.Button(label="Connect")
                btn.add_css_class("suggested-action")
                btn.connect("clicked", lambda _b, n=vpn.name: self._vpn_toggle(n, True))
            btn.set_valign(Gtk.Align.CENTER)
            row.add_suffix(btn)
            group.add(row)
            self._vpn_rows.append(row)

    def _vpn_toggle(self, name: str, up: bool) -> None:
        ok, msg = net_api.connection_up(name) if up else net_api.connection_down(name)
        self.toast(msg if ok else f"Failed: {msg}")
        self.refresh_vpn()

    # ── Startup apps ─────────────────────────────────────────
    def build_startup(self) -> Gtk.Widget:
        startup_api.ensure_startup_files(HYPRLAND_LUA)
        self._startup_apps = startup_api.load_startup_apps()

        intro = Adw.PreferencesGroup(
            title="On Login",
            description="Toggle apps that start with Hyprland. Click Apply to save, or Start Now to launch enabled ones immediately.",
        )

        self._startup_group = Adw.PreferencesGroup(title="Apps")
        self._rebuild_startup_rows()

        custom = Adw.PreferencesGroup(title="Add Custom App")
        self._custom_name = Adw.EntryRow(title="Name")
        self._custom_name.set_text("")
        custom.add(self._custom_name)
        self._custom_cmd = Adw.EntryRow(title="Command")
        self._custom_cmd.set_text("")
        custom.add(self._custom_cmd)
        add_btn = Adw.ButtonRow(title="Add to Startup List")
        add_btn.connect("activated", lambda *_: self._add_custom_startup())
        custom.add(add_btn)

        actions = Adw.PreferencesGroup(title="Actions")
        start_now = Adw.ButtonRow(title="Start Enabled Apps Now")
        start_now.connect("activated", lambda *_: self.start_enabled_now())
        actions.add(start_now)
        save_btn = Adw.ButtonRow(title="Save Startup Config")
        save_btn.connect("activated", lambda *_: self.save_startup())
        actions.add(save_btn)

        tip = Adw.PreferencesGroup(
            description="Tip: keep Waybar off while using Caelestia Shell to avoid two bars. "
            "Hyprland reload does not re-run startup — use Start Now or log out/in.",
        )
        return self.page_shell(intro, self._startup_group, custom, actions, tip)

    def _rebuild_startup_rows(self) -> None:
        group = self._startup_group
        if group is None:
            return
        for row in list(self._startup_rows):
            group.remove(row)
        self._startup_rows = []

        builtin_ids = {a.id for a in startup_api.DEFAULT_APPS}
        for app in self._startup_apps:
            running = startup_api.is_running(app)
            status = "Running" if running else "Stopped"
            row = Adw.ActionRow(title=app.name, subtitle=f"{app.description} · {status}")
            row.set_title_lines(1)
            row.set_subtitle_lines(2)

            switch = Gtk.Switch()
            switch.set_active(app.enabled)
            switch.set_valign(Gtk.Align.CENTER)
            switch.connect("notify::active", self._on_startup_toggle, app.id)
            row.add_suffix(switch)
            row.set_activatable_widget(switch)

            start_btn = Gtk.Button(label="Start")
            start_btn.set_valign(Gtk.Align.CENTER)
            start_btn.add_css_class("flat")
            start_btn.connect("clicked", lambda _b, i=app.id: self._startup_start_one(i))
            row.add_suffix(start_btn)

            stop_btn = Gtk.Button(label="Stop")
            stop_btn.set_valign(Gtk.Align.CENTER)
            stop_btn.add_css_class("flat")
            stop_btn.connect("clicked", lambda _b, i=app.id: self._startup_stop_one(i))
            row.add_suffix(stop_btn)

            if app.id not in builtin_ids:
                remove_btn = Gtk.Button(label="Remove")
                remove_btn.set_valign(Gtk.Align.CENTER)
                remove_btn.add_css_class("destructive-action")
                remove_btn.connect("clicked", lambda _b, i=app.id: self._startup_remove_one(i))
                row.add_suffix(remove_btn)

            group.add(row)
            self._startup_rows.append(row)

    def _on_startup_toggle(self, switch: Gtk.Switch, _pspec, app_id: str) -> None:
        for app in self._startup_apps:
            if app.id == app_id:
                app.enabled = switch.get_active()
                break

    def _startup_start_one(self, app_id: str) -> None:
        app = next((a for a in self._startup_apps if a.id == app_id), None)
        if not app:
            return
        ok, msg = startup_api.start_app(app)
        self.toast(msg if ok else f"Failed: {msg}")
        self.refresh_startup()

    def _startup_stop_one(self, app_id: str) -> None:
        app = next((a for a in self._startup_apps if a.id == app_id), None)
        if not app:
            return
        ok, msg = startup_api.stop_app(app)
        self.toast(msg if ok else f"Failed: {msg}")
        self.refresh_startup()

    def _startup_remove_one(self, app_id: str) -> None:
        self._startup_apps = startup_api.remove_app(app_id)
        self._rebuild_startup_rows()
        self.toast("Removed custom app")

    def _add_custom_startup(self) -> None:
        name = (self._custom_name.get_text() if self._custom_name else "").strip()
        cmd = (self._custom_cmd.get_text() if self._custom_cmd else "").strip()
        if not name or not cmd:
            self.toast("Enter both a name and a command")
            return
        self._startup_apps = startup_api.add_custom_app(name, cmd, enabled=True)
        if self._custom_name:
            self._custom_name.set_text("")
        if self._custom_cmd:
            self._custom_cmd.set_text("")
        self._rebuild_startup_rows()
        self.toast(f"Added {name}")

    def save_startup(self, quiet: bool = False) -> None:
        startup_api.save_startup_apps(self._startup_apps)
        startup_api.ensure_hyprland_uses_startup(HYPRLAND_LUA)
        if not quiet:
            self.toast("Startup config saved · takes effect next login (or use Start Now)")

    def start_enabled_now(self) -> None:
        startup_api.save_startup_apps(self._startup_apps)
        notes = startup_api.start_enabled(self._startup_apps)
        self.refresh_startup()
        self.toast(" · ".join(notes) if notes else "Nothing enabled")

    def refresh_startup(self) -> None:
        # Preserve toggle state from UI, refresh running labels
        enabled_map = {a.id: a.enabled for a in self._startup_apps}
        loaded = startup_api.load_startup_apps()
        for app in loaded:
            if app.id in enabled_map:
                app.enabled = enabled_map[app.id]
        self._startup_apps = loaded
        self._rebuild_startup_rows()

    # ── System information ───────────────────────────────────
    def build_system(self) -> Gtk.Widget:
        sections = sysinfo_api.collect()
        groups: list[Adw.PreferencesGroup] = []
        self._sys_groups = {}
        self._sys_rows = {}

        for title, rows in sections.items():
            group = Adw.PreferencesGroup(title=title)
            row_widgets: list[Adw.ActionRow] = []
            for item in rows:
                row = Adw.ActionRow(title=item.title, subtitle=item.subtitle or "—")
                row.set_subtitle_lines(3)
                group.add(row)
                row_widgets.append(row)
            self._sys_groups[title] = group
            self._sys_rows[title] = row_widgets
            groups.append(group)

        actions = Adw.PreferencesGroup(title="Actions")
        refresh = Adw.ButtonRow(title="Refresh")
        refresh.connect("activated", lambda *_: self.refresh_system())
        actions.add(refresh)
        copy = Adw.ButtonRow(title="Copy Summary")
        copy.connect("activated", lambda *_: self.copy_system_summary())
        actions.add(copy)
        groups.append(actions)

        return self.page_shell(*groups)

    def refresh_system(self, quiet: bool = False) -> None:
        sections = sysinfo_api.collect()
        for title, items in sections.items():
            rows = self._sys_rows.get(title, [])
            for idx, item in enumerate(items):
                if idx < len(rows):
                    rows[idx].set_title(item.title)
                    rows[idx].set_subtitle(item.subtitle or "—")
            # If GPU count changed, rebuild is heavier — skip for now
        if not quiet:
            self.toast("System info refreshed")

    def copy_system_summary(self) -> None:
        sections = sysinfo_api.collect()
        lines: list[str] = []
        for title, items in sections.items():
            lines.append(f"[{title}]")
            for item in items:
                lines.append(f"{item.title}: {item.subtitle}")
            lines.append("")
        text = "\n".join(lines).strip() + "\n"
        display = self.win.get_display()
        if display is not None:
            display.get_clipboard().set(text)
            self.toast("System summary copied")
        else:
            self.toast("Could not access clipboard")

    # ── Cron jobs ────────────────────────────────────────────
    def build_cron(self) -> Gtk.Widget:
        status = Adw.PreferencesGroup(title="Cron Service")
        self._cron_status = Adw.ActionRow(title="Status", subtitle=self._cron_status_text())
        status.add(self._cron_status)
        refresh = Adw.ButtonRow(title="Refresh")
        refresh.connect("activated", lambda *_: self.refresh_cron())
        status.add(refresh)

        self._cron_group = Adw.PreferencesGroup(title="Scheduled Jobs")
        self._cron_jobs = []
        self.refresh_cron(quiet=True)

        editor = Adw.PreferencesGroup(title="Add Job")
        preset = Adw.ComboRow(title="Schedule")
        preset.set_model(Gtk.StringList.new([p[0] for p in cron_api.PRESETS]))
        preset.set_selected(4)  # Every day at 09:00
        preset.connect("notify::selected", self._on_cron_preset)
        self._cron_preset = preset
        editor.add(preset)

        self._cron_minute = Adw.EntryRow(title="Minute")
        self._cron_hour = Adw.EntryRow(title="Hour")
        self._cron_dom = Adw.EntryRow(title="Day of month")
        self._cron_month = Adw.EntryRow(title="Month")
        self._cron_dow = Adw.EntryRow(title="Day of week")
        for row, value in (
            (self._cron_minute, "0"),
            (self._cron_hour, "9"),
            (self._cron_dom, "*"),
            (self._cron_month, "*"),
            (self._cron_dow, "*"),
        ):
            row.set_text(value)
            editor.add(row)

        self._cron_comment = Adw.EntryRow(title="Label (optional)")
        self._cron_comment.set_text("")
        editor.add(self._cron_comment)
        self._cron_command = Adw.EntryRow(title="Command")
        self._cron_command.set_text("")
        editor.add(self._cron_command)

        add_btn = Adw.ButtonRow(title="Add Cron Job")
        add_btn.connect("activated", lambda *_: self._cron_add())
        editor.add(add_btn)

        actions = Adw.PreferencesGroup(title="Actions")
        save = Adw.ButtonRow(title="Save Crontab")
        save.connect("activated", lambda *_: self.save_cron())
        actions.add(save)

        tip = Adw.PreferencesGroup(
            description="Uses your user crontab (`crontab -e`). "
            "Day of week: 0/7=Sunday … 5=Friday, 6=Saturday. "
            "Example command: /usr/bin/notify-send 'Hello' 'Cron works'",
        )
        return self.page_shell(status, self._cron_group, editor, actions, tip)

    def _cron_status_text(self) -> str:
        if not cron_api.crontab_available():
            return "crontab missing — " + cron_api.install_hint()
        if cron_api.cron_daemon_active():
            return "cronie running"
        return "crontab OK, but daemon inactive — sudo systemctl enable --now cronie"

    def refresh_cron(self, quiet: bool = False) -> None:
        if self._cron_status:
            self._cron_status.set_subtitle(self._cron_status_text())

        group = self._cron_group
        if group is None:
            return

        for row in list(self._cron_rows):
            group.remove(row)
        self._cron_rows = []

        if not cron_api.crontab_available():
            row = Adw.ActionRow(
                title="Cron not installed",
                subtitle=cron_api.install_hint(),
            )
            group.add(row)
            self._cron_rows.append(row)
            if not quiet:
                self.toast("Install cronie to manage cron jobs")
            return

        ok, jobs, err = cron_api.list_jobs()
        if not ok:
            row = Adw.ActionRow(title="Could not read crontab", subtitle=err)
            group.add(row)
            self._cron_rows.append(row)
            if not quiet:
                self.toast(f"crontab error: {err}")
            return

        self._cron_jobs = jobs
        if not jobs:
            row = Adw.ActionRow(title="No cron jobs yet", subtitle="Add one below")
            group.add(row)
            self._cron_rows.append(row)
        else:
            for idx, job in enumerate(jobs):
                title = job.comment or job.command
                row = Adw.ActionRow(title=title, subtitle=f"{job.summary} · {job.command}")
                row.set_title_lines(1)
                row.set_subtitle_lines(2)

                switch = Gtk.Switch()
                switch.set_active(job.enabled)
                switch.set_valign(Gtk.Align.CENTER)
                switch.connect("notify::active", self._on_cron_toggle, idx)
                row.add_suffix(switch)
                row.set_activatable_widget(switch)

                remove = Gtk.Button(label="Remove")
                remove.set_valign(Gtk.Align.CENTER)
                remove.add_css_class("destructive-action")
                remove.connect("clicked", lambda _b, i=idx: self._cron_remove(i))
                row.add_suffix(remove)

                group.add(row)
                self._cron_rows.append(row)

        if not quiet:
            self.toast(f"{len(jobs)} cron job(s)")

    def _on_cron_preset(self, row: Adw.ComboRow, _pspec) -> None:
        idx = row.get_selected()
        if idx < 0 or idx >= len(cron_api.PRESETS):
            return
        _label, minute, hour, dom, month, dow = cron_api.PRESETS[idx]
        if not minute and not hour:
            return  # Custom — leave fields alone
        for entry, value in (
            (self._cron_minute, minute),
            (self._cron_hour, hour),
            (self._cron_dom, dom),
            (self._cron_month, month),
            (self._cron_dow, dow),
        ):
            if entry is not None:
                entry.set_text(value)

    def _on_cron_toggle(self, switch: Gtk.Switch, _pspec, idx: int) -> None:
        if 0 <= idx < len(self._cron_jobs):
            self._cron_jobs[idx].enabled = switch.get_active()

    def _cron_remove(self, idx: int) -> None:
        if 0 <= idx < len(self._cron_jobs):
            removed = self._cron_jobs.pop(idx)
            ok, msg = cron_api.save_jobs(self._cron_jobs)
            self.refresh_cron(quiet=True)
            self.toast(f"Removed job" if ok else f"Failed: {msg}")
            _ = removed

    def _cron_add(self) -> None:
        if not cron_api.crontab_available():
            self.toast(cron_api.install_hint())
            return
        minute = self._cron_minute.get_text().strip() if self._cron_minute else "*"
        hour = self._cron_hour.get_text().strip() if self._cron_hour else "*"
        dom = self._cron_dom.get_text().strip() if self._cron_dom else "*"
        month = self._cron_month.get_text().strip() if self._cron_month else "*"
        dow = self._cron_dow.get_text().strip() if self._cron_dow else "*"
        command = self._cron_command.get_text().strip() if self._cron_command else ""
        comment = self._cron_comment.get_text().strip() if self._cron_comment else ""

        err = cron_api.validate_fields(minute, hour, dom, month, dow, command)
        if err:
            self.toast(err)
            return

        self._cron_jobs.append(
            CronJob(
                minute=minute,
                hour=hour,
                dom=dom,
                month=month,
                dow=dow,
                command=command,
                enabled=True,
                comment=comment,
            )
        )
        ok, msg = cron_api.save_jobs(self._cron_jobs)
        if ok and self._cron_command:
            self._cron_command.set_text("")
        if ok and self._cron_comment:
            self._cron_comment.set_text("")
        self.refresh_cron(quiet=True)
        self.toast("Cron job added" if ok else f"Failed: {msg}")

    def save_cron(self) -> None:
        if not cron_api.crontab_available():
            self.toast(cron_api.install_hint())
            return
        ok, msg = cron_api.save_jobs(self._cron_jobs)
        self.toast("Crontab saved" if ok else f"Failed: {msg}")
        self.refresh_cron(quiet=True)
