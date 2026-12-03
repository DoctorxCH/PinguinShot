"""Frozen-screen multi-monitor region and window-click selection overlay."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable, List, Optional, Tuple

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from ..annotations import load_cairo_surface  # noqa: E402
from ..capture import crop_region, get_monitors_info  # noqa: E402
from ..i18n import t  # noqa: E402


class _MonitorOverlayWindow(Gtk.Window):
    """Fullscreen borderless overlay displaying a frozen monitor slice for drag or window click."""

    def __init__(
        self,
        app: Gtk.Application,
        surface: cairo.ImageSurface,
        crop_rect: Tuple[int, int, int, int],
        snap_size: Optional[Tuple[int, int]],
        hint_text: str,
        on_done: Callable[[int, int, int, int], None],
        on_cancel: Callable[[], None],
    ) -> None:
        super().__init__(application=app, decorated=False)
        self._surface = surface
        self._sx, self._sy, self._sw, self._sh = crop_rect
        self._snap_size = snap_size
        self._hint_text = hint_text
        self._on_done = on_done
        self._on_cancel = on_cancel

        self._dragging = False
        self._start_x = 0.0
        self._start_y = 0.0
        self._curr_x = 0.0
        self._curr_y = 0.0
        self._hover_x = -1.0
        self._hover_y = -1.0

        cursor = Gdk.Cursor.new_from_name("crosshair")
        if cursor is not None:
            self.set_cursor(cursor)

        self._area = Gtk.DrawingArea(hexpand=True, vexpand=True)
        self._area.set_draw_func(self._on_draw)
        self.set_child(self._area)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        self._area.add_controller(motion)

        drag = Gtk.GestureDrag()
        drag.set_button(1)
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self._area.add_controller(drag)

        rclick = Gtk.GestureClick()
        rclick.set_button(3)
        rclick.connect("pressed", lambda *_a: self._on_cancel())
        self._area.add_controller(rclick)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

    def _on_key_pressed(self, _ctrl: Gtk.EventControllerKey, keyval: int, _kc: int, _st: Gdk.ModifierType) -> bool:
        if keyval == Gdk.KEY_Escape:
            self._on_cancel()
            return True
        return False

    def _on_motion(self, _ctrl: Gtk.EventControllerMotion, x: float, y: float) -> None:
        self._hover_x = x
        self._hover_y = y
        if self._snap_size is not None and not self._dragging:
            self._area.queue_draw()

    def _on_leave(self, _ctrl: Gtk.EventControllerMotion) -> None:
        self._hover_x = -1.0
        self._hover_y = -1.0
        if self._snap_size is not None and not self._dragging:
            self._area.queue_draw()

    def _snap_rect_widget(self, width: int, height: int) -> Optional[Tuple[float, float, float, float]]:
        if self._snap_size is None or self._hover_x < 0 or self._hover_y < 0:
            return None
        snap_w = min(float(width), max(40.0, float(self._snap_size[0])))
        snap_h = min(float(height), max(40.0, float(self._snap_size[1])))
        rx = max(0.0, min(float(width) - snap_w, self._hover_x - snap_w / 2.0))
        ry = max(0.0, min(float(height) - snap_h, self._hover_y - snap_h / 2.0))
        return (rx, ry, snap_w, snap_h)

    def _on_drag_begin(self, _gesture: Gtk.GestureDrag, x: float, y: float) -> None:
        self._dragging = True
        self._start_x = x
        self._start_y = y
        self._curr_x = x
        self._curr_y = y
        self._hover_x = x
        self._hover_y = y
        self._area.queue_draw()

    def _on_drag_update(self, _gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        self._curr_x = self._start_x + offset_x
        self._curr_y = self._start_y + offset_y
        self._area.queue_draw()

    def _on_drag_end(self, _gesture: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if not self._dragging:
            return
        self._dragging = False
        end_x = self._start_x + offset_x
        end_y = self._start_y + offset_y

        widget_w = max(1, self._area.get_width())
        widget_h = max(1, self._area.get_height())

        lx1 = max(0.0, min(self._start_x, end_x))
        ly1 = max(0.0, min(self._start_y, end_y))
        lx2 = min(float(widget_w), max(self._start_x, end_x))
        ly2 = min(float(widget_h), max(self._start_y, end_y))

        sel_w = lx2 - lx1
        sel_h = ly2 - ly1
        if sel_w < 6 or sel_h < 6:
            snap = self._snap_rect_widget(widget_w, widget_h)
            if snap is not None:
                lx1, ly1, sel_w, sel_h = snap
            else:
                self._area.queue_draw()
                return

        scale_x = self._sw / widget_w
        scale_y = self._sh / widget_h
        img_x = int(round(self._sx + lx1 * scale_x))
        img_y = int(round(self._sy + ly1 * scale_y))
        img_w = max(1, int(round(sel_w * scale_x)))
        img_h = max(1, int(round(sel_h * scale_y)))
        self._on_done(img_x, img_y, img_w, img_h)

    def _on_draw(self, _area: Gtk.DrawingArea, ctx: cairo.Context, width: int, height: int) -> None:
        if width <= 0 or height <= 0:
            return

        ctx.save()
        ctx.scale(width / max(1, self._sw), height / max(1, self._sh))
        ctx.set_source_surface(self._surface, -self._sx, -self._sy)
        ctx.paint()
        ctx.restore()

        ctx.save()
        ctx.set_source_rgba(0.03, 0.05, 0.09, 0.44)
        ctx.rectangle(0, 0, width, height)
        ctx.fill()
        ctx.restore()

        ctx.save()
        ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        ctx.set_font_size(13)
        ext = ctx.text_extents(self._hint_text)
        pw = ext.width + 28
        ph = 30
        px = (width - pw) / 2.0
        py = 18.0
        ctx.set_source_rgba(0.07, 0.09, 0.14, 0.84)
        _rounded_pill(ctx, px, py, pw, ph, 15.0)
        ctx.fill()
        ctx.set_source_rgba(0.95, 0.97, 1.0, 0.96)
        ctx.move_to(px + 14, py + 20)
        ctx.show_text(self._hint_text)
        ctx.restore()

        rect_to_draw: Optional[Tuple[float, float, float, float]] = None
        if self._dragging:
            rx = max(0.0, min(self._start_x, self._curr_x))
            ry = max(0.0, min(self._start_y, self._curr_y))
            rw = min(float(width), max(self._start_x, self._curr_x)) - rx
            rh = min(float(height), max(self._start_y, self._curr_y)) - ry
            if rw >= 2 and rh >= 2:
                rect_to_draw = (rx, ry, rw, rh)
        elif self._snap_size is not None:
            rect_to_draw = self._snap_rect_widget(width, height)

        if rect_to_draw is None:
            return

        rx, ry, rw, rh = rect_to_draw

        ctx.save()
        ctx.rectangle(rx, ry, rw, rh)
        ctx.clip()
        ctx.scale(width / max(1, self._sw), height / max(1, self._sh))
        ctx.set_source_surface(self._surface, -self._sx, -self._sy)
        ctx.paint()
        ctx.restore()

        ctx.save()
        ctx.set_source_rgba(0.21, 0.52, 0.89, 1.0)
        ctx.set_line_width(2.2)
        ctx.rectangle(rx, ry, rw, rh)
        ctx.stroke()

        handle = 4.0
        ctx.set_source_rgba(1.0, 1.0, 1.0, 1.0)
        for hx, hy in ((rx, ry), (rx + rw, ry), (rx, ry + rh), (rx + rw, ry + rh)):
            ctx.arc(hx, hy, handle, 0, 2 * math.pi)
            ctx.fill_preserve()
            ctx.set_source_rgba(0.21, 0.52, 0.89, 1.0)
            ctx.set_line_width(1.5)
            ctx.stroke()
            ctx.set_source_rgba(1.0, 1.0, 1.0, 1.0)

        pix_w = max(1, int(round(rw * self._sw / max(1, width))))
        pix_h = max(1, int(round(rh * self._sh / max(1, height))))
        dim_label = f"{pix_w} × {pix_h} px"
        ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        ctx.set_font_size(12.5)
        dext = ctx.text_extents(dim_label)
        bw = dext.width + 18
        bh = 24
        bx = rx
        by = ry - bh - 6 if ry >= bh + 10 else ry + rh + 6
        if bx + bw > width:
            bx = max(4.0, width - bw - 4)
        ctx.set_source_rgba(0.11, 0.44, 0.85, 0.92)
        _rounded_pill(ctx, bx, by, bw, bh, 7.0)
        ctx.fill()
        ctx.set_source_rgba(1.0, 1.0, 1.0, 1.0)
        ctx.move_to(bx + 9, by + 16.5)
        ctx.show_text(dim_label)
        ctx.restore()


def _rounded_pill(ctx: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w / 2.0, h / 2.0)
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    ctx.close_path()


class AreaSelectionOverlay:
    """Manages one fullscreen frozen overlay per monitor for interactive cropping or window click."""

    def __init__(
        self,
        app: Gtk.Application,
        full_image_path: Path,
        on_selected: Callable[[Path], None],
        on_cancelled: Callable[[], None],
        snap_size: Optional[Tuple[int, int]] = None,
    ) -> None:
        self._app = app
        self._full_image_path = full_image_path
        self._on_selected = on_selected
        self._on_cancelled = on_cancelled
        self._snap_size = snap_size
        self._windows: List[_MonitorOverlayWindow] = []
        self._finished = False

    def show(self) -> None:
        surface = load_cairo_surface(self._full_image_path)
        img_w = surface.get_width()
        img_h = surface.get_height()
        hint_text = t("overlay.window_hint" if self._snap_size is not None else "overlay.hint")

        display = Gdk.Display.get_default()
        monitors = get_monitors_info()
        gdk_monitors = display.get_monitors() if display is not None else None

        if gdk_monitors is not None and gdk_monitors.get_n_items() > 0 and monitors:
            min_x = min(m.x for m in monitors)
            min_y = min(m.y for m in monitors)
            max_x = max(m.x + m.width for m in monitors)
            max_y = max(m.y + m.height for m in monitors)
            total_w = max(1, max_x - min_x)
            total_h = max(1, max_y - min_y)
            sx_scale = img_w / total_w
            sy_scale = img_h / total_h

            for idx, mon in enumerate(monitors):
                rx = max(0, min(img_w - 1, int(round((mon.x - min_x) * sx_scale))))
                ry = max(0, min(img_h - 1, int(round((mon.y - min_y) * sy_scale))))
                rw = max(1, min(img_w - rx, int(round(mon.width * sx_scale))))
                rh = max(1, min(img_h - ry, int(round(mon.height * sy_scale))))
                win = _MonitorOverlayWindow(
                    self._app,
                    surface,
                    (rx, ry, rw, rh),
                    self._snap_size,
                    hint_text,
                    self._handle_done,
                    self._handle_cancel,
                )
                gdk_mon = gdk_monitors.get_item(idx) if idx < gdk_monitors.get_n_items() else None
                if gdk_mon is not None:
                    win.fullscreen_on_monitor(gdk_mon)
                else:
                    win.fullscreen()
                self._windows.append(win)
        else:
            win = _MonitorOverlayWindow(
                self._app,
                surface,
                (0, 0, img_w, img_h),
                self._snap_size,
                hint_text,
                self._handle_done,
                self._handle_cancel,
            )
            win.fullscreen()
            self._windows.append(win)

        for win in self._windows:
            win.present()

    def _close_all(self) -> None:
        for win in self._windows:
            try:
                win.close()
            except Exception:
                pass
        self._windows.clear()

    def _handle_done(self, x: int, y: int, w: int, h: int) -> None:
        if self._finished:
            return
        self._finished = True
        self._close_all()

        def _finish() -> bool:
            cropped = crop_region(self._full_image_path, x, y, w, h)
            self._on_selected(cropped)
            return False

        GLib.idle_add(_finish)

    def _handle_cancel(self) -> None:
        if self._finished:
            return
        self._finished = True
        self._close_all()
        self._on_cancelled()
