"""Read-only system permission and readiness checks for PinguinShot."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from typing import List, Tuple

from . import APP_ID
from .capture import get_session_kind
from .config import AppConfig
from .shortcuts import get_pinguin_gnome_sync_status, normalize_accelerator, scan_all_shortcuts


@dataclass
class PermissionStatus:
    """Represents one readiness / permission check shown in the Setup dialog."""

    id: str
    ready: bool
    detail: str
    optional: bool = False


def check_portal_screenshot_permission() -> Tuple[bool, str]:
    """Read-only check whether `APP_ID` already has portal screenshot permission."""
    session, _de = get_session_kind()
    if session != "wayland":
        return (True, "X11")
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib

        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        res = bus.call_sync(
            "org.freedesktop.impl.portal.PermissionStore",
            "/org/freedesktop/impl/portal/PermissionStore",
            "org.freedesktop.impl.portal.PermissionStore",
            "Lookup",
            GLib.Variant("(ss)", ("screenshot", "screenshot")),
            None,
            Gio.DBusCallFlags.NONE,
            1000,
            None,
        )
        perms, _data = res.unpack()
        if isinstance(perms, dict):
            app_perms = perms.get(APP_ID, [])
            if "yes" in [str(x).lower() for x in app_perms]:
                return (True, "Portal allowed")
    except Exception:
        pass
    return (False, "Portal prompt pending")


def check_shortcuts_readiness(cfg: AppConfig) -> Tuple[bool, int, List[str]]:
    """Return `(synced_in_gnome, conflict_count, conflict_names)`."""
    gnome_ok, synced = get_pinguin_gnome_sync_status(cfg)
    if not gnome_ok:
        return (True, 0, [])

    entries = scan_all_shortcuts(cfg)
    pinguin_norms = {
        normalize_accelerator(cfg.shortcut_fullscreen),
        normalize_accelerator(cfg.shortcut_area),
        normalize_accelerator(cfg.shortcut_window),
    }
    pinguin_norms.discard("")

    conflict_names: List[str] = []
    for entry in entries:
        if entry.source == "pinguin-shot":
            continue
        if entry.source == "gnome-custom" and "pinguin-shot-" in entry.custom_path:
            continue
        if not entry.enabled:
            continue
        if any(normalize_accelerator(a) in pinguin_norms for a in entry.accelerators):
            conflict_names.append(entry.name)

    return (synced and not conflict_names, len(conflict_names), conflict_names)


def check_clipboard_and_storage(cfg: AppConfig) -> Tuple[bool, str]:
    """Check persistent clipboard tool and writable save folder."""
    session, _ = get_session_kind()
    clip_ok = True
    if session == "wayland":
        clip_ok = shutil.which("wl-copy") is not None
    elif session == "x11":
        clip_ok = shutil.which("xclip") is not None or shutil.which("xsel") is not None

    save_dir = cfg.get_save_path()
    try:
        save_dir.mkdir(parents=True, exist_ok=True)
        dir_ok = os.access(save_dir, os.W_OK)
    except Exception:
        dir_ok = False

    if clip_ok and dir_ok:
        return (True, str(save_dir))
    if not clip_ok:
        return (False, "wl-copy missing")
    return (False, "Folder not writable")


def collect_setup_checklist(cfg: AppConfig) -> List[PermissionStatus]:
    """Return all 3 readiness items for the Setup & Permissions dialog."""
    portal_ok, portal_detail = check_portal_screenshot_permission()
    sc_ok, conflict_cnt, _names = check_shortcuts_readiness(cfg)
    clip_ok, clip_detail = check_clipboard_and_storage(cfg)

    return [
        PermissionStatus("portal", portal_ok, portal_detail),
        PermissionStatus("shortcuts", sc_ok, f"{conflict_cnt} conflicts" if conflict_cnt else "OK"),
        PermissionStatus("storage", clip_ok, clip_detail, optional=False),
    ]
