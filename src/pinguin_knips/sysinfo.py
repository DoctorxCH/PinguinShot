"""System environment summary for diagnostics and bug reports."""

from __future__ import annotations

import os
import platform
import shutil
from pathlib import Path

from . import __version__


def _read_os_pretty_name() -> str:
    os_release = Path("/etc/os-release")
    if os_release.is_file():
        for line in os_release.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    return platform.platform()


def collect_system_info() -> str:
    """Collect non-sensitive system details for GitHub bug reports."""
    lines = [
        f"App: PinguinKnips {__version__}",
        f"OS: {_read_os_pretty_name()}",
        f"Kernel: {platform.release()}",
        f"Desktop: {os.environ.get('XDG_CURRENT_DESKTOP', 'unknown')}",
        f"Session: {os.environ.get('XDG_SESSION_TYPE', 'unknown')}",
        f"Python: {platform.python_version()}",
    ]
    tools = ["gsettings", "wl-copy", "grim", "spectacle", "gnome-screenshot", "scrot", "import"]
    available = [t for t in tools if shutil.which(t)]
    lines.append(f"CLI tools: {', '.join(available) if available else 'none'}")

    try:
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gdk, Gtk

        lines.append(
            f"GTK/Adw: {Gtk.get_major_version()}.{Gtk.get_minor_version()} / "
            f"{Adw.get_major_version()}.{Adw.get_minor_version()}"
        )
        display = Gdk.Display.get_default()
        if display is not None:
            lines.append(f"Monitors: {display.get_monitors().get_n_items()}")
    except Exception:
        pass
    return "\n".join(lines)
