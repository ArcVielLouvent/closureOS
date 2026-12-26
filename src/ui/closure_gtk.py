#!/usr/bin/env python3
"""Shared look of every Closure OS GTK window."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gtk  # type: ignore  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent.parent
THEME_CANDIDATES = (
    Path("/usr/share/themes/PRTS-Crimson/gtk-3.0/gtk.css"),
    _REPO / "themes" / "gtk-prts-crimson" / "gtk-3.0" / "gtk.css",
)
EMBLEM_CANDIDATES = (
    Path("/usr/share/closure-os/icons/closure-emblem-128.png"),
    _REPO / "assets" / "icons" / "closure-emblem-128.png",
)


def apply_theme() -> None:
    """Dark base plus the PRTS-Crimson stylesheet, even if the session theme was changed."""
    settings = Gtk.Settings.get_default()
    if settings is not None:
        settings.set_property("gtk-application-prefer-dark-theme", True)
        settings.set_property("gtk-enable-animations", True)
    for css in THEME_CANDIDATES:
        if css.is_file():
            provider = Gtk.CssProvider()
            provider.load_from_path(str(css))
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            break
    for icon in EMBLEM_CANDIDATES:
        if icon.is_file():
            Gtk.Window.set_default_icon_from_file(str(icon))
            break


def emblem_image(size: int) -> Gtk.Image:
    """The Closure pet logo at the requested size (empty image if the asset is missing)."""
    for icon in EMBLEM_CANDIDATES:
        if icon.is_file():
            return Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(str(icon), size, size, True))
    return Gtk.Image()
