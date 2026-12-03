"""Cross-desktop screenshot capture, active-window detection, and clipboard helpers."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import urllib.parse
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PIL import Image

from . import APP_ID


@dataclass
class MonitorInfo:
    """Logical monitor geometry reported by GDK."""

    index: int
    connector: str
    model: str
    x: int
    y: int
    width: int
    height: int
    scale: float
    is_primary: bool = False

    @property
    def label(self) -> str:
        name = self.connector or self.model or f"Monitor {self.index + 1}"
        return f"{name} ({self.width}×{self.height})"


def get_monitors_info() -> List[MonitorInfo]:
    """Return list of monitors from Gdk.Display."""
    monitors: List[MonitorInfo] = []
    try:
        import gi

        gi.require_version("Gdk", "4.0")
        from gi.repository import Gdk

        display = Gdk.Display.get_default()
        if display is None:
            return monitors
        model = display.get_monitors()
        for idx in range(model.get_n_items()):
            mon = model.get_item(idx)
            geo = mon.get_geometry()
            monitors.append(
                MonitorInfo(
                    index=idx,
                    connector=str(mon.get_connector() or ""),
                    model=str(mon.get_model() or ""),
                    x=int(geo.x),
                    y=int(geo.y),
                    width=int(geo.width),
                    height=int(geo.height),
                    scale=float(mon.get_scale_factor() or 1.0),
                    is_primary=(idx == 0),
                )
            )
    except Exception:
        pass
    return monitors


def get_window_monitor_index(window) -> Optional[int]:
    """Return the Gdk.Monitor index currently containing `window`, or None."""
    if window is None:
        return None
    try:
        import gi

        gi.require_version("Gdk", "4.0")
        from gi.repository import Gdk

        display = Gdk.Display.get_default()
        surface = window.get_surface() if hasattr(window, "get_surface") else None
        if display is None or surface is None:
            return None
        target_mon = display.get_monitor_at_surface(surface)
        if target_mon is None:
            return None
        model = display.get_monitors()
        for idx in range(model.get_n_items()):
            if model.get_item(idx) == target_mon:
                return idx
    except Exception:
        pass
    return None


def get_session_kind() -> Tuple[str, str]:
    """Return `(session_type, desktop)` e.g. `('wayland', 'gnome')`."""
    session = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if not session:
        session = "wayland" if os.environ.get("WAYLAND_DISPLAY") else "x11"
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    if "gnome" in desktop:
        de = "gnome"
    elif "kde" in desktop or "plasma" in desktop:
        de = "kde"
    elif "sway" in desktop:
        de = "sway"
    elif "hyprland" in desktop:
        de = "hyprland"
    elif "xfce" in desktop:
        de = "xfce"
    else:
        de = desktop or "generic"
    return session, de


def get_active_window_rect() -> Optional[Tuple[int, int, int, int]]:
    """Best-effort detection of the focused window's global `(x, y, w, h)` rect."""
    session, de = get_session_kind()

    if de == "hyprland" and shutil.which("hyprctl"):
        try:
            info = json.loads(subprocess.check_output(["hyprctl", "activewindow", "-j"], text=True))
            ax, ay = info["at"]
            aw, ah = info["size"]
            if aw > 0 and ah > 0:
                return (int(ax), int(ay), int(aw), int(ah))
        except Exception:
            pass

    if de == "gnome":
        try:
            import gi

            gi.require_version("Gio", "2.0")
            from gi.repository import Gio

            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            ret = bus.call_sync(
                "org.gnome.Shell",
                "/org/gnome/Shell/Introspect",
                "org.gnome.Shell.Introspect",
                "GetWindows",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                800,
                None,
            )
            windows = ret.unpack()[0]
            for props in windows.values():
                if props.get("has-focus"):
                    x = int(props.get("x", 0))
                    y = int(props.get("y", 0))
                    w = int(props.get("width", 0))
                    h = int(props.get("height", 0))
                    if w > 0 and h > 0:
                        return (x, y, w, h)
        except Exception:
            pass

    if session == "x11" and shutil.which("xdotool"):
        try:
            out = subprocess.check_output(
                ["xdotool", "getactivewindow", "getwindowgeometry", "--shell"],
                text=True,
                stderr=subprocess.DEVNULL,
            )
            vals = {}
            for line in out.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    vals[k.strip()] = int(v.strip())
            if vals.get("WIDTH", 0) > 0 and vals.get("HEIGHT", 0) > 0:
                return (vals["X"], vals["Y"], vals["WIDTH"], vals["HEIGHT"])
        except Exception:
            pass

    return None


def get_active_window_size() -> Optional[Tuple[int, int]]:
    """Detect the focused window's `(width, height)` in logical pixels via AT-SPI or rect."""
    rect = get_active_window_rect()
    if rect is not None:
        return (rect[2], rect[3])

    try:
        import gi

        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi

        desktop = Atspi.get_desktop(0)
        for i in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(i)
            if not app:
                continue
            for j in range(app.get_child_count()):
                win = app.get_child_at_index(j)
                if not win:
                    continue
                states = win.get_state_set()
                if states and states.contains(Atspi.StateType.ACTIVE):
                    comp = win.get_component_iface()
                    if comp:
                        ext = comp.get_extents(Atspi.CoordType.SCREEN)
                        if ext.width > 20 and ext.height > 20:
                            return (int(ext.width), int(ext.height))
    except Exception:
        pass
    return None


def detect_current_monitor_index(monitors: List[MonitorInfo]) -> Optional[int]:
    """Best-effort monitor index where the currently focused window lives."""
    if not monitors:
        return None
    rect = get_active_window_rect()
    if rect is not None:
        cx = rect[0] + rect[2] // 2
        cy = rect[1] + rect[3] // 2
        for m in monitors:
            if m.x <= cx < m.x + m.width and m.y <= cy < m.y + m.height:
                return m.index

    size = get_active_window_size()
    if size is not None:
        w, _h = size
        matches = [m.index for m in monitors if abs(m.width - w) <= 16]
        if len(matches) == 1:
            return matches[0]
    return 0


def _register_portal_app_id() -> None:
    """Register APP_ID with xdg-desktop-portal Registry when running outside Flatpak."""
    if Path("/.flatpak-info").is_file():
        return
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib

        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.host.portal.Registry",
            "Register",
            GLib.Variant("(sa{sv})", (APP_ID, {})),
            None,
            Gio.DBusCallFlags.NONE,
            1000,
            None,
        )
    except Exception:
        pass


def _uri_to_path(uri: str) -> Path:
    parsed = urllib.parse.urlparse(uri)
    return Path(urllib.parse.unquote(parsed.path))


def _safe_xdp_parent(parent_window):
    """Return Xdp.Parent only if `parent_window` is visible, mapped, and has a valid surface."""
    if parent_window is None:
        return None
    try:
        if not parent_window.get_visible() or not parent_window.get_mapped():
            return None
        if parent_window.get_surface() is None:
            return None
        import gi

        gi.require_version("XdpGtk4", "1.0")
        from gi.repository import XdpGtk4

        return XdpGtk4.parent_new_gtk(parent_window)
    except Exception:
        return None


def _take_portal_screenshot_async(
    interactive: bool,
    parent_window,
    on_done: Callable[[Optional[Path], Optional[str]], None],
) -> bool:
    """Trigger `Xdp.Portal.take_screenshot` asynchronously on the running GLib main loop."""
    try:
        import gi

        gi.require_version("Xdp", "1.0")
        from gi.repository import GLib, Xdp
    except Exception:
        return False

    _register_portal_app_id()
    portal = Xdp.Portal()
    xdp_parent = _safe_xdp_parent(parent_window)
    flags = Xdp.ScreenshotFlags.INTERACTIVE if interactive else Xdp.ScreenshotFlags(0)

    def _finished(src, res):
        try:
            uri = src.take_screenshot_finish(res)
            if uri:
                p = _uri_to_path(uri)
                if p.is_file():
                    on_done(p, None)
                    return
            on_done(None, "No screenshot file returned")
        except GLib.Error as err:
            on_done(None, str(err))

    portal.take_screenshot(xdp_parent, flags, None, _finished)
    return True


def _capture_via_dbus_portal(interactive: bool = False) -> Optional[Path]:
    """Direct Gio.DBus fallback for org.freedesktop.portal.Screenshot without libportal."""
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
    except Exception:
        return None

    _register_portal_app_id()
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    sender = bus.get_unique_name().lstrip(":").replace(".", "_")
    token = f"pinguin_knips_{uuid.uuid4().hex[:12]}"
    request_path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"

    result_holder: dict = {"path": None, "cancelled": False}
    loop = GLib.MainLoop()

    def _on_signal(_conn, _sender, _obj_path, _iface, _signal, params, *_args):
        code, results = params.unpack()
        if code == 0 and isinstance(results, dict) and "uri" in results:
            p = _uri_to_path(str(results["uri"]))
            if p.is_file():
                result_holder["path"] = p
        elif code == 1:
            result_holder["cancelled"] = True
        loop.quit()

    sub_id = bus.signal_subscribe(
        "org.freedesktop.portal.Desktop",
        "org.freedesktop.portal.Request",
        "Response",
        request_path,
        None,
        Gio.DBusSignalFlags.NO_MATCH_RULE,
        _on_signal,
    )

    def _on_timeout():
        loop.quit()
        return False

    timeout_id = GLib.timeout_add_seconds(30 if interactive else 12, _on_timeout)
    try:
        opts = {
            "handle_token": GLib.Variant("s", token),
            "interactive": GLib.Variant("b", interactive),
            "modal": GLib.Variant("b", interactive),
        }
        bus.call_sync(
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.Screenshot",
            "Screenshot",
            GLib.Variant("(sa{sv})", ("", opts)),
            None,
            Gio.DBusCallFlags.NONE,
            5000,
            None,
        )
        loop.run()
    finally:
        GLib.source_remove(timeout_id)
        bus.signal_unsubscribe(sub_id)

    if result_holder["cancelled"]:
        raise InterruptedError("Screenshot cancelled")
    return result_holder["path"]


def _make_temp_png() -> Path:
    fd, path = tempfile.mkstemp(prefix="pinguin_knips_", suffix=".png")
    os.close(fd)
    return Path(path)


def _try_direct_fullscreen_sync(include_cursor: bool) -> Optional[Path]:
    session, de = get_session_kind()

    if session == "wayland" and de in ("sway", "hyprland") and shutil.which("grim"):
        out = _make_temp_png()
        cmd = ["grim"] + (["-c"] if include_cursor else []) + [str(out)]
        if subprocess.run(cmd, capture_output=True).returncode == 0 and out.is_file() and out.stat().st_size > 0:
            return out
        out.unlink(missing_ok=True)

    if de == "kde" and shutil.which("spectacle"):
        out = _make_temp_png()
        cmd = ["spectacle", "-f", "-b", "-n", "-o", str(out)] + (["-p"] if include_cursor else [])
        if subprocess.run(cmd, capture_output=True).returncode == 0 and out.is_file() and out.stat().st_size > 0:
            return out
        out.unlink(missing_ok=True)

    if de == "gnome":
        try:
            import gi

            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib

            out = _make_temp_png()
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            ret = bus.call_sync(
                "org.gnome.Shell.Screenshot",
                "/org/gnome/Shell/Screenshot",
                "org.gnome.Shell.Screenshot",
                "Screenshot",
                GLib.Variant("(bbs)", (include_cursor, False, str(out))),
                None,
                Gio.DBusCallFlags.NONE,
                3000,
                None,
            )
            ok, used = ret.unpack()
            if ok and Path(used).is_file() and Path(used).stat().st_size > 0:
                return Path(used)
            out.unlink(missing_ok=True)
        except Exception:
            pass
    return None


def _try_cli_fullscreen_fallback() -> Optional[Path]:
    for cmd_builder in (
        lambda p: ["gnome-screenshot", "-f", str(p)] if shutil.which("gnome-screenshot") else None,
        lambda p: ["grim", str(p)] if shutil.which("grim") else None,
        lambda p: ["scrot", str(p)] if shutil.which("scrot") else None,
        lambda p: ["maim", str(p)] if shutil.which("maim") else None,
        lambda p: ["import", "-window", "root", str(p)] if shutil.which("import") else None,
    ):
        out = _make_temp_png()
        cmd = cmd_builder(out)
        if cmd:
            res = subprocess.run(cmd, capture_output=True)
            if res.returncode == 0 and out.is_file() and out.stat().st_size > 0:
                return out
        out.unlink(missing_ok=True)
    return None


def capture_fullscreen_async(
    include_cursor: bool,
    parent_window,
    on_success: Callable[[Path], None],
    on_error: Callable[[str, bool], None],
) -> None:
    """Non-blocking fullscreen capture safe for running GTK4 GUI loops."""
    direct = _try_direct_fullscreen_sync(include_cursor)
    if direct is not None:
        on_success(direct)
        return

    def _portal_cb(path: Optional[Path], err: Optional[str]) -> None:
        if path is not None:
            on_success(path)
            return
        if err and "cancel" in err.lower():
            on_error(err, True)
            return
        fallback = _try_cli_fullscreen_fallback()
        if fallback is not None:
            on_success(fallback)
        else:
            on_error(err or "Screenshot failed", False)

    # Always pass parent_window=None when window may be hidden/unmapped during capture
    if _take_portal_screenshot_async(False, None, _portal_cb):
        return

    def _worker() -> None:
        try:
            from gi.repository import GLib

            p = _capture_via_dbus_portal(interactive=False) or _try_cli_fullscreen_fallback()
            if p is not None:
                GLib.idle_add(lambda: (on_success(p), False)[1])
            else:
                GLib.idle_add(lambda: (on_error("No working screenshot backend found", False), False)[1])
        except InterruptedError as exc:
            from gi.repository import GLib

            msg = str(exc)
            GLib.idle_add(lambda: (on_error(msg, True), False)[1])
        except Exception as exc:
            from gi.repository import GLib

            msg = str(exc)
            GLib.idle_add(lambda: (on_error(msg, False), False)[1])

    threading.Thread(target=_worker, daemon=True).start()


def try_direct_window_capture_sync(include_cursor: bool = False) -> Optional[Path]:
    """Attempt immediate active-window capture without showing a system picker."""
    session, de = get_session_kind()

    if de == "kde" and shutil.which("spectacle"):
        out = _make_temp_png()
        if subprocess.run(["spectacle", "-a", "-b", "-n", "-o", str(out)], capture_output=True).returncode == 0:
            if out.is_file() and out.stat().st_size > 0:
                return out
        out.unlink(missing_ok=True)

    if de == "hyprland" and shutil.which("hyprctl") and shutil.which("grim"):
        rect = get_active_window_rect()
        if rect is not None:
            out = _make_temp_png()
            if subprocess.run(["grim", "-g", f"{rect[0]},{rect[1]} {rect[2]}x{rect[3]}", str(out)], capture_output=True).returncode == 0:
                if out.is_file() and out.stat().st_size > 0:
                    return out
            out.unlink(missing_ok=True)

    if de == "gnome":
        try:
            import gi

            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib

            out = _make_temp_png()
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            ret = bus.call_sync(
                "org.gnome.Shell.Screenshot",
                "/org/gnome/Shell/Screenshot",
                "org.gnome.Shell.Screenshot",
                "ScreenshotWindow",
                GLib.Variant("(bbbs)", (True, include_cursor, False, str(out))),
                None,
                Gio.DBusCallFlags.NONE,
                3000,
                None,
            )
            ok, used = ret.unpack()
            if ok and Path(used).is_file() and Path(used).stat().st_size > 0:
                return Path(used)
            out.unlink(missing_ok=True)
        except Exception:
            pass

    if session == "x11":
        if shutil.which("scrot"):
            out = _make_temp_png()
            if subprocess.run(["scrot", "-u", str(out)], capture_output=True).returncode == 0 and out.is_file():
                if out.stat().st_size > 0:
                    return out
            out.unlink(missing_ok=True)
        if shutil.which("xprop") and shutil.which("import"):
            try:
                prop = subprocess.check_output(["xprop", "-root", "_NET_ACTIVE_WINDOW"], text=True)
                win_id = prop.strip().split()[-1]
                if win_id.startswith("0x") and win_id != "0x0":
                    out = _make_temp_png()
                    if subprocess.run(["import", "-window", win_id, str(out)], capture_output=True).returncode == 0:
                        if out.is_file() and out.stat().st_size > 0:
                            return out
                    out.unlink(missing_ok=True)
            except Exception:
                pass

    return None


def capture_window_portal_async(
    on_success: Callable[[Path], None],
    on_error: Callable[[str, bool], None],
) -> None:
    """Open GNOME's interactive portal screenshot picker asynchronously."""

    def _portal_cb(path: Optional[Path], err: Optional[str]) -> None:
        if path is not None:
            on_success(path)
        else:
            cancelled = bool(err and "cancel" in err.lower())
            on_error(err or "Window capture cancelled", cancelled)

    if not _take_portal_screenshot_async(True, None, _portal_cb):
        on_error("Interactive portal unavailable", False)


def compute_monitor_crop_box(
    image_size: Tuple[int, int],
    monitor_mode: str,
    monitors: List[MonitorInfo],
    active_monitor_index: Optional[int] = None,
) -> Optional[Tuple[int, int, int, int]]:
    """Compute `(left, top, right, bottom)` in image pixels for a monitor mode."""
    if not monitors or monitor_mode == "all":
        return None

    target: Optional[MonitorInfo] = None
    if monitor_mode == "current":
        idx = active_monitor_index if active_monitor_index is not None else detect_current_monitor_index(monitors)
        if idx is not None:
            target = next((m for m in monitors if m.index == idx), monitors[0])
        else:
            target = next((m for m in monitors if m.is_primary), monitors[0])
    elif monitor_mode == "primary":
        target = next((m for m in monitors if m.is_primary), monitors[0])
    elif monitor_mode.startswith("monitor:"):
        ident = monitor_mode.split(":", 1)[1]
        for m in monitors:
            if str(m.index) == ident or m.connector == ident:
                target = m
                break
    if target is None or len(monitors) <= 1:
        return None

    min_x = min(m.x for m in monitors)
    min_y = min(m.y for m in monitors)
    max_x = max(m.x + m.width for m in monitors)
    max_y = max(m.y + m.height for m in monitors)
    total_w = max(1, max_x - min_x)
    total_h = max(1, max_y - min_y)

    img_w, img_h = image_size
    scale_x = img_w / total_w
    scale_y = img_h / total_h

    left = max(0, int(round((target.x - min_x) * scale_x)))
    top = max(0, int(round((target.y - min_y) * scale_y)))
    right = min(img_w, int(round((target.x - min_x + target.width) * scale_x)))
    bottom = min(img_h, int(round((target.y - min_y + target.height) * scale_y)))
    if right <= left or bottom <= top:
        return None
    return (left, top, right, bottom)


def crop_for_monitor(
    image_path: Path,
    monitor_mode: str,
    monitors: Optional[List[MonitorInfo]] = None,
    active_monitor_index: Optional[int] = None,
) -> Path:
    """Crop full virtual desktop image to the configured monitor if requested."""
    mons = monitors if monitors is not None else get_monitors_info()
    with Image.open(image_path) as img:
        box = compute_monitor_crop_box(
            img.size,
            monitor_mode,
            mons,
            active_monitor_index=active_monitor_index,
        )
        if box is None:
            return image_path
        cropped = img.crop(box)
        out = _make_temp_png()
        cropped.save(out, format="PNG")
        return out


def crop_region(image_path: Path, x: int, y: int, width: int, height: int) -> Path:
    """Crop `(x, y, width, height)` in image pixels into a new temporary PNG."""
    with Image.open(image_path) as img:
        img_w, img_h = img.size
        left = max(0, min(img_w - 1, int(x)))
        top = max(0, min(img_h - 1, int(y)))
        right = max(left + 1, min(img_w, int(x + width)))
        bottom = max(top + 1, min(img_h, int(y + height)))
        cropped = img.crop((left, top, right, bottom))
        out = _make_temp_png()
        cropped.save(out, format="PNG")
        return out


def save_image_file(src_path: Path, dest_path: Path, file_format: str = "png") -> Path:
    """Save `src_path` to `dest_path` in PNG or JPEG format."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src_path) as img:
        if file_format == "jpeg":
            rgb = img.convert("RGB")
            rgb.save(dest_path, format="JPEG", quality=93)
        else:
            img.save(dest_path, format="PNG")
    return dest_path


def copy_image_to_clipboard(image_path: Path, persist_cli: bool = True) -> bool:
    """Copy a PNG image to the Wayland/X11 clipboard."""
    if not image_path.is_file():
        return False

    with Image.open(image_path) as img:
        tmp_png: Optional[Path] = None
        if image_path.suffix.lower() != ".png":
            tmp_png = _make_temp_png()
            img.save(tmp_png, format="PNG")
            png_bytes = tmp_png.read_bytes()
            tmp_png.unlink(missing_ok=True)
        else:
            png_bytes = image_path.read_bytes()

    copied = False
    try:
        import gi

        gi.require_version("Gdk", "4.0")
        from gi.repository import Gdk, GLib

        display = Gdk.Display.get_default()
        if display is not None:
            provider = Gdk.ContentProvider.new_for_bytes("image/png", GLib.Bytes.new(png_bytes))
            display.get_clipboard().set_content(provider)
            copied = True
    except Exception:
        pass

    if persist_cli:
        session, _ = get_session_kind()
        if session == "wayland" and shutil.which("wl-copy"):
            try:
                proc = subprocess.Popen(
                    ["wl-copy", "--type", "image/png"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                assert proc.stdin is not None
                proc.stdin.write(png_bytes)
                proc.stdin.close()
                copied = True
            except Exception:
                pass
        elif session == "x11" and shutil.which("xclip"):
            try:
                subprocess.run(
                    ["xclip", "-selection", "clipboard", "-t", "image/png"],
                    input=png_bytes,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
                copied = True
            except Exception:
                pass

    return copied
