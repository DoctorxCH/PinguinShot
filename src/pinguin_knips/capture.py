"""Cross-desktop screenshot capture and Wayland/X11 clipboard helpers."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import urllib.parse
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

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


def _capture_via_libportal(interactive: bool = False, parent_window=None) -> Optional[Path]:
    """Take screenshot via libportal (`Xdp.Portal`), returning temporary PNG path or None."""
    try:
        import gi

        gi.require_version("Xdp", "1.0")
        from gi.repository import GLib, Xdp
    except Exception:
        return None

    _register_portal_app_id()
    portal = Xdp.Portal()
    xdp_parent = None
    if parent_window is not None:
        try:
            gi.require_version("XdpGtk4", "1.0")
            from gi.repository import XdpGtk4

            xdp_parent = XdpGtk4.parent_new_gtk(parent_window)
        except Exception:
            xdp_parent = None

    flags = Xdp.ScreenshotFlags.INTERACTIVE if interactive else Xdp.ScreenshotFlags(0)
    result_holder: dict = {"path": None, "error": None}
    loop = GLib.MainLoop()

    def _on_done(src, res):
        try:
            uri = src.take_screenshot_finish(res)
            if uri:
                p = _uri_to_path(uri)
                if p.is_file():
                    result_holder["path"] = p
        except GLib.Error as err:
            result_holder["error"] = str(err)
        finally:
            loop.quit()

    def _on_timeout():
        result_holder["error"] = "Portal screenshot timed out"
        loop.quit()
        return False

    timeout_id = GLib.timeout_add_seconds(30 if interactive else 12, _on_timeout)
    portal.take_screenshot(xdp_parent, flags, None, _on_done)
    loop.run()
    GLib.source_remove(timeout_id)

    if result_holder["path"] is not None:
        return result_holder["path"]
    if result_holder["error"] and "cancelled" in result_holder["error"].lower():
        raise InterruptedError("Screenshot cancelled")
    return None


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


def capture_fullscreen_raw(include_cursor: bool = False, parent_window=None) -> Path:
    """Capture the entire virtual desktop (all monitors) into a temporary PNG file."""
    session, de = get_session_kind()

    # 1. wlroots native (Sway / Hyprland) if grim exists
    if session == "wayland" and de in ("sway", "hyprland") and shutil.which("grim"):
        out = _make_temp_png()
        cmd = ["grim"]
        if include_cursor:
            cmd.append("-c")
        cmd.append(str(out))
        res = subprocess.run(cmd, capture_output=True)
        if res.returncode == 0 and out.is_file() and out.stat().st_size > 0:
            return out
        out.unlink(missing_ok=True)

    # 2. KDE Spectacle non-interactive fullscreen
    if de == "kde" and shutil.which("spectacle"):
        out = _make_temp_png()
        cmd = ["spectacle", "-f", "-b", "-n", "-o", str(out)]
        if include_cursor:
            cmd.append("-p")
        res = subprocess.run(cmd, capture_output=True)
        if res.returncode == 0 and out.is_file() and out.stat().st_size > 0:
            return out
        out.unlink(missing_ok=True)

    # 3. GNOME Shell D-Bus (works if permitted / older GNOME)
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
                5000,
                None,
            )
            ok, used = ret.unpack()
            if ok and Path(used).is_file() and Path(used).stat().st_size > 0:
                return Path(used)
            out.unlink(missing_ok=True)
        except Exception:
            pass

    # 4. XDG Desktop Portal (Primary Fedora / GNOME Wayland path)
    portal_path = _capture_via_libportal(interactive=False, parent_window=parent_window)
    if portal_path is not None:
        return portal_path

    dbus_path = _capture_via_dbus_portal(interactive=False)
    if dbus_path is not None:
        return dbus_path

    # 5. CLI fallbacks (gnome-screenshot, grim, scrot, maim, ImageMagick import)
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

    raise RuntimeError("No working screenshot backend found (portal/grim/spectacle/scrot).")


def capture_window_raw(include_cursor: bool = False, parent_window=None) -> Path:
    """Capture the active window (or native portal interactive window picker on GNOME Wayland)."""
    session, de = get_session_kind()

    # 1. KDE Spectacle active window
    if de == "kde" and shutil.which("spectacle"):
        out = _make_temp_png()
        res = subprocess.run(["spectacle", "-a", "-b", "-n", "-o", str(out)], capture_output=True)
        if res.returncode == 0 and out.is_file() and out.stat().st_size > 0:
            return out
        out.unlink(missing_ok=True)

    # 2. Hyprland active window via hyprctl + grim
    if de == "hyprland" and shutil.which("hyprctl") and shutil.which("grim"):
        try:
            info = json.loads(subprocess.check_output(["hyprctl", "activewindow", "-j"], text=True))
            ax, ay = info["at"]
            aw, ah = info["size"]
            if aw > 0 and ah > 0:
                out = _make_temp_png()
                res = subprocess.run(["grim", "-g", f"{ax},{ay} {aw}x{ah}", str(out)], capture_output=True)
                if res.returncode == 0 and out.is_file() and out.stat().st_size > 0:
                    return out
                out.unlink(missing_ok=True)
        except Exception:
            pass

    # 3. GNOME Shell D-Bus ScreenshotWindow (if permitted)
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
                5000,
                None,
            )
            ok, used = ret.unpack()
            if ok and Path(used).is_file() and Path(used).stat().st_size > 0:
                return Path(used)
            out.unlink(missing_ok=True)
        except Exception:
            pass

    # 4. X11 active window via scrot -u / maim -i / xprop
    if session == "x11":
        if shutil.which("scrot"):
            out = _make_temp_png()
            res = subprocess.run(["scrot", "-u", str(out)], capture_output=True)
            if res.returncode == 0 and out.is_file() and out.stat().st_size > 0:
                return out
            out.unlink(missing_ok=True)
        if shutil.which("xprop") and shutil.which("import"):
            try:
                prop = subprocess.check_output(["xprop", "-root", "_NET_ACTIVE_WINDOW"], text=True)
                win_id = prop.strip().split()[-1]
                if win_id.startswith("0x") and win_id != "0x0":
                    out = _make_temp_png()
                    res = subprocess.run(["import", "-window", win_id, str(out)], capture_output=True)
                    if res.returncode == 0 and out.is_file() and out.stat().st_size > 0:
                        return out
                    out.unlink(missing_ok=True)
            except Exception:
                pass

    # 5. Wayland interactive portal (GNOME native window/area picker)
    portal_path = _capture_via_libportal(interactive=True, parent_window=parent_window)
    if portal_path is not None:
        return portal_path

    dbus_path = _capture_via_dbus_portal(interactive=True)
    if dbus_path is not None:
        return dbus_path

    raise RuntimeError("Active window capture failed.")


def compute_monitor_crop_box(
    image_size: Tuple[int, int],
    monitor_mode: str,
    monitors: List[MonitorInfo],
) -> Optional[Tuple[int, int, int, int]]:
    """Compute `(left, top, right, bottom)` in image pixels for a monitor mode."""
    if not monitors or monitor_mode == "all":
        return None

    target: Optional[MonitorInfo] = None
    if monitor_mode == "primary":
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


def crop_for_monitor(image_path: Path, monitor_mode: str, monitors: Optional[List[MonitorInfo]] = None) -> Path:
    """Crop full virtual desktop image to the configured monitor if requested."""
    mons = monitors if monitors is not None else get_monitors_info()
    with Image.open(image_path) as img:
        box = compute_monitor_crop_box(img.size, monitor_mode, mons)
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

    # Ensure PNG bytes for clipboard compatibility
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

    # Persist clipboard on Wayland via wl-copy (forking server stays alive if app exits)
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
