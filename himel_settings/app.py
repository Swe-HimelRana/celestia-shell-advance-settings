from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

from .about import build_about_page, build_license_page
from .apply import apply_all, set_wallpaper
from .config_io import SettingsModel, list_wallpapers
from .paths import HYPRLAND_LUA, WALLPAPERS_DIR
from . import cron as cron_api
from . import startup as startup_api
from .system_pages import SystemPages
from .theme import ThemeName, apply_theme, load_theme, save_theme

# Sidebar categories: id, title, subtitle, icon-name, badge css class
CATEGORIES = [
    ("layout", "Desktop", "Gaps and window borders", "computer-symbolic", "badge-blue"),
    ("display", "Displays", "Resolution and refresh rate", "video-display-symbolic", "badge-teal"),
    ("chrome", "Appearance", "Theme, border, and side bar", "applications-graphics-symbolic", "badge-purple"),
    ("panels", "Panels", "Dashboard, launcher, weather", "view-grid-symbolic", "badge-orange"),
    ("wallpaper", "Wallpaper", "Choose a desktop background", "image-x-generic-symbolic", "badge-green"),
    ("startup", "Startup", "Apps that launch with Hyprland", "system-run-symbolic", "badge-orange"),
    ("cron", "Cron Jobs", "Schedule commands on a timer", "alarm-symbolic", "badge-pink"),
    ("system", "System", "Hardware and OS information", "dialog-information-symbolic", "badge-teal"),
    ("wifi", "Wi-Fi", "Join wireless networks", "network-wireless-symbolic", "badge-blue"),
    ("network", "Network", "Connectivity and status", "network-wired-symbolic", "badge-purple"),
    ("hotspot", "Hotspot", "Share your connection", "network-wireless-hotspot-symbolic", "badge-orange"),
    ("vpn", "VPN", "Secure tunnel connections", "network-vpn-symbolic", "badge-pink"),
    ("about", "About", "Builder and contact info", "help-about-symbolic", "badge-teal"),
    ("license", "License", "GPL-3 free software terms", "emblem-ok-symbolic", "badge-green"),
]


class HimelSettingsApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id="dev.himel.settings",
            flags=Gio.ApplicationFlags.FLAGS_NONE,
        )
        self.model = SettingsModel.load()
        self._wallpaper_pending: str | None = None

    def do_activate(self) -> None:
        win = self.props.active_window
        if not win:
            win = SettingsWindow(application=self)
        win.present()


class SettingsWindow(Adw.ApplicationWindow):
    def __init__(self, application: HimelSettingsApp) -> None:
        super().__init__(application=application, title="Settings")
        self.app = application
        self.add_css_class("macos-settings")
        self.set_default_size(960, 680)
        # Keep a modest minimum so higher display scales still fit on-screen.
        self.set_size_request(560, 420)

        self._load_css()
        self.system = SystemPages(self, self._toast)

        self.toast = Adw.ToastOverlay()
        self.set_content(self.toast)

        split = Adw.NavigationSplitView()
        split.set_min_sidebar_width(180)
        split.set_max_sidebar_width(240)
        split.set_sidebar_width_fraction(0.24)
        split.set_vexpand(True)
        split.set_hexpand(True)
        self.split = split
        self.toast.set_child(split)

        sidebar_page = Adw.NavigationPage.new(self._build_sidebar(), "Settings")
        self.content_page = Adw.NavigationPage.new(self._build_content(), "Details")
        split.set_sidebar(sidebar_page)
        split.set_content(self.content_page)

        # Collapse to single-pane when the window (or scaled logical width) is tight.
        for condition in ("max-width: 900px", "max-width: 52rem"):
            try:
                bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(condition))
                bp.add_setter(split, "collapsed", True)
                self.add_breakpoint(bp)
                break
            except GLib.Error:
                continue

        self._select_category("layout")

    def _load_css(self) -> None:
        css_path = Path(__file__).with_name("style.css")
        provider = Gtk.CssProvider()
        provider.load_from_path(str(css_path))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _build_sidebar(self) -> Adw.ToolbarView:
        toolbar = Adw.ToolbarView()
        toolbar.add_css_class("macos-sidebar")

        # No default header chrome — macOS puts "Settings" in the pane itself
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(False)
        header.set_show_start_title_buttons(True)
        header.set_title_widget(Gtk.Label())  # empty, keep window controls only
        header.add_css_class("flat")
        toolbar.add_top_bar(header)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        box.set_hexpand(True)
        box.set_vexpand(True)

        title = Gtk.Label(label="Settings", xalign=0)
        title.add_css_class("macos-sidebar-title")
        box.append(title)

        self.search = Gtk.SearchEntry(placeholder_text="Search")
        self.search.add_css_class("macos-search")
        self.search.connect("search-changed", self._on_search)
        box.append(self.search)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_vexpand(True)

        self.nav_list = Gtk.ListBox()
        self.nav_list.add_css_class("macos-nav-list")
        self.nav_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.nav_list.connect("row-selected", self._on_nav_selected)
        scrolled.set_child(self.nav_list)
        box.append(scrolled)

        self._nav_rows: dict[str, Gtk.ListBoxRow] = {}
        for cat_id, name, subtitle, icon, badge in CATEGORIES:
            row = self._nav_row(cat_id, name, subtitle, icon, badge)
            self.nav_list.append(row)
            self._nav_rows[cat_id] = row

        toolbar.set_content(box)
        return toolbar

    def _nav_row(self, cat_id: str, name: str, subtitle: str, icon: str, badge: str) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.cat_id = cat_id  # type: ignore[attr-defined]
        row.search_text = f"{name} {subtitle}".lower()  # type: ignore[attr-defined]

        h = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        h.set_margin_start(4)
        h.set_margin_end(4)
        h.set_margin_top(4)
        h.set_margin_bottom(4)

        badge_box = Gtk.Box()
        badge_box.add_css_class("macos-icon-badge")
        badge_box.add_css_class(badge)
        badge_box.set_valign(Gtk.Align.CENTER)
        img = Gtk.Image.new_from_icon_name(icon)
        img.set_pixel_size(14)
        badge_box.append(img)
        h.append(badge_box)

        text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text_col.set_hexpand(True)
        text_col.set_valign(Gtk.Align.CENTER)

        label = Gtk.Label(label=name, xalign=0)
        label.add_css_class("macos-nav-label")
        label.set_ellipsize(Pango.EllipsizeMode.END)
        text_col.append(label)

        info = Gtk.Label(label=subtitle, xalign=0)
        info.add_css_class("macos-nav-info")
        info.set_ellipsize(Pango.EllipsizeMode.END)
        info.set_wrap(False)
        text_col.append(info)

        h.append(text_col)
        row.set_child(h)
        return row

    def _build_content(self) -> Adw.ToolbarView:
        toolbar = Adw.ToolbarView()
        toolbar.add_css_class("macos-content")

        header = Adw.HeaderBar()
        header.set_show_start_title_buttons(False)
        header.set_show_end_title_buttons(True)
        header.add_css_class("flat")
        header.set_title_widget(Gtk.Label())
        toolbar.add_top_bar(header)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.set_hexpand(True)
        outer.set_vexpand(True)

        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        head.add_css_class("macos-content-header")
        self.page_title = Gtk.Label(xalign=0)
        self.page_title.add_css_class("macos-page-title")
        self.page_title.set_wrap(True)
        self.page_title.set_ellipsize(Pango.EllipsizeMode.END)
        self.page_subtitle = Gtk.Label(xalign=0)
        self.page_subtitle.add_css_class("macos-page-subtitle")
        self.page_subtitle.set_wrap(True)
        self.page_subtitle.set_ellipsize(Pango.EllipsizeMode.END)
        head.append(self.page_title)
        head.append(self.page_subtitle)
        outer.append(head)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.add_css_class("macos-toolbar-actions")
        actions.set_hexpand(True)

        self.apply_btn = Gtk.Button(label="Apply")
        self.apply_btn.add_css_class("macos-apply")
        self.apply_btn.connect("clicked", self.on_apply)
        actions.append(self.apply_btn)

        self.reload_btn = Gtk.Button(label="Reload")
        self.reload_btn.add_css_class("macos-secondary")
        self.reload_btn.connect("clicked", self.on_reload_only)
        actions.append(self.reload_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        actions.append(spacer)

        self.extra_btn = Gtk.Button(label="Open Folder")
        self.extra_btn.add_css_class("macos-secondary")
        self.extra_btn.connect("clicked", self.on_extra_action)
        self.extra_btn.set_visible(False)
        actions.append(self.extra_btn)

        outer.append(actions)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_vexpand(True)
        self.stack.set_hexpand(True)

        self.stack.add_named(self._scroll(self._page_layout()), "layout")
        self.stack.add_named(self._scroll(self.system.build_display()), "display")
        self.stack.add_named(self._scroll(self._page_chrome()), "chrome")
        self.stack.add_named(self._scroll(self._page_panels()), "panels")
        self.stack.add_named(self._scroll(self._page_wallpaper()), "wallpaper")
        self.stack.add_named(self._scroll(self.system.build_startup()), "startup")
        self.stack.add_named(self._scroll(self.system.build_cron()), "cron")
        self.stack.add_named(self._scroll(self.system.build_system()), "system")
        self.stack.add_named(self._scroll(self.system.build_wifi()), "wifi")
        self.stack.add_named(self._scroll(self.system.build_network()), "network")
        self.stack.add_named(self._scroll(self.system.build_hotspot()), "hotspot")
        self.stack.add_named(self._scroll(self.system.build_vpn()), "vpn")
        self.stack.add_named(self._scroll(build_about_page()), "about")
        self.stack.add_named(self._scroll(build_license_page()), "license")

        outer.append(self.stack)
        toolbar.set_content(outer)
        return toolbar

    def _scroll(self, child: Gtk.Widget) -> Gtk.ScrolledWindow:
        scrolled = Gtk.ScrolledWindow()
        # Allow horizontal scroll as a last resort so controls are never clipped.
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_propagate_natural_width(False)
        scrolled.set_propagate_natural_height(False)
        child.set_hexpand(True)
        scrolled.set_child(child)
        scrolled.set_vexpand(True)
        scrolled.set_hexpand(True)
        return scrolled

    def _page_shell(self, *groups: Adw.PreferencesGroup) -> Gtk.Widget:
        page = Adw.PreferencesPage()
        page.add_css_class("macos-card-wrap")
        page.set_hexpand(True)
        for group in groups:
            page.add(group)
        clamp = Adw.Clamp(child=page, maximum_size=720, tightening_threshold=480)
        clamp.set_margin_bottom(20)
        clamp.set_hexpand(True)
        return clamp

    def _page_layout(self) -> Gtk.Widget:
        m = self.app.model
        group = Adw.PreferencesGroup(title="Windows")
        group.add(self._spin_row("Gaps Between Windows", "", m.gaps_in, 0, 40, self._set_int("gaps_in")))
        group.add(self._spin_row("Gaps to Screen Edge", "", m.gaps_out, 0, 60, self._set_int("gaps_out")))
        group.add(self._spin_row("Window Border Width", "", m.border_size, 0, 12, self._set_int("border_size")))
        return self._page_shell(group)

    def _page_chrome(self) -> Gtk.Widget:
        m = self.app.model

        appearance = Adw.PreferencesGroup(title="Theme")
        theme_row = Adw.ComboRow(title="Appearance")
        theme_row.set_model(Gtk.StringList.new(["System", "Light", "Dark"]))
        current = load_theme()
        theme_row.set_selected({"system": 0, "light": 1, "dark": 2}[current])
        theme_row.connect("notify::selected", self._on_theme)
        appearance.add(theme_row)

        border = Adw.PreferencesGroup(title="Screen Border")
        border.add(self._spin_row("Thickness", "", m.border_thickness, 0, 40, self._set_int("border_thickness")))
        border.add(self._spin_row("Corner Radius", "", m.border_rounding, 0, 48, self._set_int("border_rounding")))

        bar = Adw.PreferencesGroup(title="Side Bar")
        bar.add(self._spin_row("Content Width", "", m.bar_inner_width, 28, 120, self._set_int("bar_inner_width")))
        return self._page_shell(appearance, border, bar)

    def _page_panels(self) -> Gtk.Widget:
        m = self.app.model
        density = Adw.PreferencesGroup(title="Density")
        density.add(self._scale_row("Padding", m.padding_scale, 0.5, 1.3, self._set_float("padding_scale")))
        density.add(self._scale_row("Spacing", m.spacing_scale, 0.5, 1.3, self._set_float("spacing_scale")))
        density.add(self._scale_row("Text Size", m.font_scale, 0.7, 1.3, self._set_float("font_scale")))

        dash = Adw.PreferencesGroup(title="Dashboard and Launcher")
        dash.add(
            self._spin_row(
                "Launcher Rows",
                "",
                m.launcher_max_shown,
                3,
                12,
                self._set_int("launcher_max_shown"),
            )
        )
        media = Adw.SwitchRow(title="Show Media Tab")
        media.set_active(m.show_media)
        media.connect("notify::active", lambda row, _p: self._assign("show_media", row.get_active()))
        dash.add(media)

        weather = Adw.PreferencesGroup(title="Weather")
        units = Adw.ComboRow(title="Temperature")
        units.set_model(Gtk.StringList.new(["Celsius", "Fahrenheit"]))
        units.set_selected(0 if m.weather_units == "Celsius" else 1)
        units.connect("notify::selected", self._on_units)
        weather.add(units)

        return self._page_shell(density, dash, weather)

    def _page_wallpaper(self) -> Gtk.Widget:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        outer.add_css_class("macos-card-wrap")
        outer.set_margin_top(4)

        intro = Gtk.Label(
            label=f"Choose a picture from {WALLPAPERS_DIR.name}. Click Apply to set it.",
            xalign=0,
            wrap=True,
        )
        intro.add_css_class("dim-label")
        outer.append(intro)

        flow = Gtk.FlowBox()
        flow.add_css_class("wallpaper-grid")
        flow.set_valign(Gtk.Align.START)
        flow.set_max_children_per_line(3)
        flow.set_min_children_per_line(1)
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_homogeneous(True)
        flow.set_column_spacing(10)
        flow.set_row_spacing(10)
        flow.set_hexpand(True)
        self._wall_flow = flow

        for path in list_wallpapers():
            flow.append(self._wallpaper_tile(path))

        if flow.get_first_child() is None:
            empty = Gtk.Label(label="No wallpapers yet. Add PNG or JPG files to the Wallpapers folder.", xalign=0)
            empty.add_css_class("dim-label")
            outer.append(empty)
        else:
            outer.append(flow)

        clamp = Adw.Clamp(child=outer, maximum_size=820, tightening_threshold=520)
        clamp.set_margin_bottom(20)
        clamp.set_hexpand(True)
        return clamp

    def _wallpaper_tile(self, path: Path) -> Gtk.FlowBoxChild:
        child = Gtk.FlowBoxChild()
        child.set_size_request(140, 90)
        child.path = str(path)  # type: ignore[attr-defined]

        btn = Gtk.Button()
        btn.add_css_class("wallpaper-card")
        btn.add_css_class("flat")
        btn.set_hexpand(True)
        btn.set_vexpand(True)

        picture = Gtk.Picture()
        picture.set_content_fit(Gtk.ContentFit.COVER)
        picture.set_can_shrink(True)
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 420, 240, True)
            picture.set_paintable(Gdk.Texture.new_for_pixbuf(pixbuf))
        except GLib.Error:
            picture.set_file(Gio.File.new_for_path(str(path)))

        overlay = Gtk.Overlay()
        overlay.set_child(picture)
        label = Gtk.Label(label=path.name, wrap=True, xalign=0.5)
        label.add_css_class("wallpaper-name")
        label.set_valign(Gtk.Align.END)
        overlay.add_overlay(label)

        btn.set_child(overlay)
        btn.connect("clicked", lambda _b, p=str(path), c=child: self._select_wallpaper(p, c))
        child.set_child(btn)

        current = self.app.model.wallpaper
        if current and str(path) == current:
            child.add_css_class("wallpaper-selected")
            self.app._wallpaper_pending = current
        return child

    def _select_wallpaper(self, path: str, child: Gtk.FlowBoxChild) -> None:
        self.app._wallpaper_pending = path
        self.app.model.dirty = True
        sibling = self._wall_flow.get_first_child()
        while sibling is not None:
            sibling.remove_css_class("wallpaper-selected")
            sibling = sibling.get_next_sibling()
        child.add_css_class("wallpaper-selected")
        self._toast(f"Selected {Path(path).name}")

    def _spin_row(self, title: str, subtitle: str, value: int, lo: int, hi: int, on_change) -> Adw.SpinRow:
        adj = Gtk.Adjustment(value=value, lower=lo, upper=hi, step_increment=1, page_increment=5)
        row = Adw.SpinRow(adjustment=adj, title=title, digits=0)
        if subtitle:
            row.set_subtitle(subtitle)
        row.set_title_lines(1)
        row.set_subtitle_lines(1)
        row.connect("changed", lambda r: on_change(int(r.get_value())))
        return row

    def _scale_row(self, title: str, value: float, lo: float, hi: float, on_change) -> Adw.ActionRow:
        row = Adw.ActionRow(title=title, subtitle=f"{value:.2f}")
        row.set_title_lines(1)
        row.set_subtitle_lines(1)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, 0.01)
        scale.set_value(value)
        scale.set_draw_value(False)
        scale.set_hexpand(True)
        scale.set_hexpand_set(True)
        # Soft minimum so high UI scales don't force the row past the pane.
        scale.set_size_request(96, -1)

        def changed(sc: Gtk.Scale) -> None:
            v = round(sc.get_value(), 2)
            row.set_subtitle(f"{v:.2f}")
            on_change(v)

        scale.connect("value-changed", changed)
        row.add_suffix(scale)
        row.set_activatable_widget(scale)
        return row

    def _set_int(self, name: str):
        return lambda value: self._assign(name, value)

    def _set_float(self, name: str):
        return lambda value: self._assign(name, value)

    def _assign(self, name: str, value) -> None:
        setattr(self.app.model, name, value)
        self.app.model.dirty = True

    def _on_units(self, row: Adw.ComboRow, _pspec) -> None:
        item = row.get_selected_item()
        if item is not None:
            self._assign("weather_units", item.get_string())

    def _on_theme(self, row: Adw.ComboRow, _pspec) -> None:
        mapping: dict[int, ThemeName] = {0: "system", 1: "light", 2: "dark"}
        theme = mapping.get(row.get_selected(), "system")
        save_theme(theme)
        apply_theme(theme)

    def _on_search(self, entry: Gtk.SearchEntry) -> None:
        query = entry.get_text().strip().lower()
        for cat_id, name, subtitle, _icon, _badge in CATEGORIES:
            row = self._nav_rows[cat_id]
            hay = f"{name} {subtitle}".lower()
            row.set_visible(not query or query in hay)

    def _on_nav_selected(self, _list: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        self._show_category(getattr(row, "cat_id", "layout"))

    def _select_category(self, cat_id: str) -> None:
        row = self._nav_rows.get(cat_id)
        if row is not None:
            self.nav_list.select_row(row)

    def _show_category(self, cat_id: str) -> None:
        meta = next((c for c in CATEGORIES if c[0] == cat_id), CATEGORIES[0])
        _id, title, subtitle, _icon, _badge = meta
        self.page_title.set_text(title)
        self.page_subtitle.set_text(subtitle)
        self.content_page.set_title(title)
        self.stack.set_visible_child_name(cat_id)
        # In collapsed (narrow/high-scale) mode, show the detail pane.
        if self.split.get_collapsed():
            self.split.set_show_content(True)

        extras = {
            "wallpaper": "Open Folder",
            "display": "Advanced…",
            "startup": "Start Now",
            "cron": "Refresh",
            "system": "Refresh",
            "wifi": "Refresh",
            "network": "Refresh",
            "vpn": "Editor",
            "about": "Website",
            "license": "GPL online",
        }
        if cat_id in extras:
            self.extra_btn.set_label(extras[cat_id])
            self.extra_btn.set_visible(True)
        else:
            self.extra_btn.set_visible(False)

        info_only = cat_id in {"about", "license", "system"}
        self.apply_btn.set_visible(not info_only)
        self.reload_btn.set_visible(not info_only)

        if cat_id == "wifi":
            self.system.refresh_wifi()
        elif cat_id == "vpn":
            self.system.refresh_vpn()
        elif cat_id == "network":
            self.system.refresh_network(quiet=True)
        elif cat_id == "startup":
            self.system.refresh_startup()
        elif cat_id == "cron":
            self.system.refresh_cron(quiet=True)
        elif cat_id == "system":
            self.system.refresh_system(quiet=True)

    def on_apply(self, _btn: Gtk.Button) -> None:
        try:
            self.app.model.save()
        except OSError as exc:
            self._toast(f"Save failed: {exc}")
            return

        # Persist startup toggles whenever Apply is pressed
        try:
            if getattr(self.system, "_startup_apps", None):
                self.system.save_startup(quiet=True)
            else:
                startup_api.ensure_startup_files(HYPRLAND_LUA)
        except OSError as exc:
            self._toast(f"Startup save failed: {exc}")
            return

        # Persist cron enable/disable toggles
        if getattr(self.system, "_cron_jobs", None) is not None and cron_api.crontab_available():
            ok, msg = cron_api.save_jobs(self.system._cron_jobs)
            if not ok:
                self._toast(f"Cron save failed: {msg}")
                return

        wall = self.app._wallpaper_pending
        notes = apply_all(wallpaper=None)
        if wall:
            ok, msg = set_wallpaper(Path(wall))
            notes.append(f"Wallpaper: {'ok' if ok else 'failed'}{f' — {msg}' if msg else ''}")
            if ok:
                self.app.model.wallpaper = wall
        self._toast("Applied · " + " · ".join(notes))

    def on_reload_only(self, _btn: Gtk.Button) -> None:
        notes = apply_all()
        self._toast("Reloaded · " + " · ".join(notes))

    def on_extra_action(self, _btn: Gtk.Button) -> None:
        cat = self.stack.get_visible_child_name()
        if cat == "wallpaper":
            WALLPAPERS_DIR.mkdir(parents=True, exist_ok=True)
            Gtk.show_uri(self, WALLPAPERS_DIR.resolve().as_uri(), Gdk.CURRENT_TIME)
        elif cat == "display":
            self.system.open_advanced_display()
        elif cat == "startup":
            self.system.start_enabled_now()
        elif cat == "cron":
            self.system.refresh_cron()
        elif cat == "system":
            self.system.refresh_system()
        elif cat == "wifi":
            self.system.refresh_wifi()
            self._toast("Wi-Fi list refreshed")
        elif cat == "network":
            self.system.refresh_network()
        elif cat == "vpn":
            self.system._open_editor()
        elif cat == "about":
            Gtk.show_uri(self, "https://himelrana.com", Gdk.CURRENT_TIME)
        elif cat == "license":
            Gtk.show_uri(self, "https://www.gnu.org/licenses/gpl-3.0.html", Gdk.CURRENT_TIME)

    def _toast(self, text: str) -> None:
        # Safe during early init before toast overlay exists
        overlay = getattr(self, "toast", None)
        if overlay is None:
            return
        overlay.add_toast(Adw.Toast(title=text, timeout=4))


def main(argv: list[str] | None = None) -> int:
    Adw.init()
    apply_theme(load_theme())
    app = HimelSettingsApp()
    return app.run(argv)
