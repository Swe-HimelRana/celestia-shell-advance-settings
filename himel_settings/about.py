from __future__ import annotations

from pathlib import Path

from gi.repository import Adw, Gtk

from . import __version__

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LICENSE_PATH = PROJECT_ROOT / "LICENSE"

ABOUT = {
    "app_name": "Himel Settings",
    "built_by": "Himel",
    "email": "contact@himelrana.com",
    "website": "https://himelrana.com",
    "license_id": "GPL-3.0-or-later",
    "license_name": "GNU General Public License v3.0",
}


def build_about_page() -> Gtk.Widget:
    page = Adw.PreferencesPage()
    page.add_css_class("macos-card-wrap")

    identity = Adw.PreferencesGroup(title=ABOUT["app_name"])
    identity.add(Adw.ActionRow(title="Version", subtitle=__version__))
    identity.add(Adw.ActionRow(title="Built by", subtitle=ABOUT["built_by"]))
    page.add(identity)

    contact = Adw.PreferencesGroup(title="Contact")
    email = Adw.ActionRow(title="Email", subtitle=ABOUT["email"])
    email.set_activatable(True)
    email.connect("activated", lambda *_: _open_uri(f"mailto:{ABOUT['email']}"))
    contact.add(email)

    web = Adw.ActionRow(title="Website", subtitle=ABOUT["website"])
    web.set_activatable(True)
    web.connect("activated", lambda *_: _open_uri(ABOUT["website"]))
    contact.add(web)
    page.add(contact)

    license_group = Adw.PreferencesGroup(title="License")
    license_group.add(
        Adw.ActionRow(
            title=ABOUT["license_name"],
            subtitle="Free software under GPL-3 — see the License page for the full text",
        )
    )
    page.add(license_group)

    clamp = Adw.Clamp(child=page, maximum_size=720, tightening_threshold=480)
    clamp.set_margin_bottom(20)
    clamp.set_hexpand(True)
    return clamp


def build_license_page() -> Gtk.Widget:
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    outer.add_css_class("macos-card-wrap")
    outer.set_margin_top(4)

    summary = Adw.PreferencesGroup(title="GNU General Public License v3")
    summary.add(
        Adw.ActionRow(
            title="This application is free software",
            subtitle="You can redistribute and modify it under the terms of the GPL-3.0",
        )
    )
    summary.add(
        Adw.ActionRow(
            title="No warranty",
            subtitle="Provided without warranty as permitted by law",
        )
    )
    link = Adw.ActionRow(title="Read online", subtitle="https://www.gnu.org/licenses/gpl-3.0.html")
    link.set_activatable(True)
    link.connect("activated", lambda *_: _open_uri("https://www.gnu.org/licenses/gpl-3.0.html"))
    summary.add(link)

    # Wrap preferences group in a clamp-friendly container
    page = Adw.PreferencesPage()
    page.add(summary)

    text_group = Adw.PreferencesGroup(title="Full license text")
    page.add(text_group)

    scrolled = Gtk.ScrolledWindow()
    scrolled.set_min_content_height(360)
    scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    scrolled.add_css_class("card")

    license_view = Gtk.TextView()
    license_view.set_editable(False)
    license_view.set_cursor_visible(False)
    license_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    license_view.set_left_margin(12)
    license_view.set_right_margin(12)
    license_view.set_top_margin(12)
    license_view.set_bottom_margin(12)
    license_view.set_monospace(True)

    buf = license_view.get_buffer()
    buf.set_text(_license_text())
    scrolled.set_child(license_view)

    # Attach scrolled text under the page via an ActionRow-like box
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    box.append(page)
    box.append(scrolled)

    clamp = Adw.Clamp(child=box, maximum_size=820, tightening_threshold=520)
    clamp.set_margin_bottom(20)
    clamp.set_margin_start(12)
    clamp.set_margin_end(12)
    clamp.set_hexpand(True)
    return clamp


def _license_text() -> str:
    if LICENSE_PATH.exists():
        try:
            return LICENSE_PATH.read_text(encoding="utf-8")
        except OSError:
            pass
    return (
        "GNU GENERAL PUBLIC LICENSE Version 3\n\n"
        "Full text unavailable locally. See https://www.gnu.org/licenses/gpl-3.0.html"
    )


def _open_uri(uri: str) -> None:
    from gi.repository import Gio

    try:
        Gio.AppInfo.launch_default_for_uri(uri, None)
    except Exception:
        pass
