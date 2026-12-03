"""Interactive Cairo annotation editor for screenshots and images."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional, Tuple

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from ..annotations import (  # noqa: E402
    DEFAULT_PALETTE,
    Annotation,
    export_annotated_image,
    hit_test_annotation,
    load_cairo_surface,
    render_annotations,
    translate_annotation,
)
from ..capture import copy_image_to_clipboard  # noqa: E402
from ..config import AppConfig, build_output_path  # noqa: E402
from ..i18n import t  # noqa: E402


class EditorView(Gtk.Box):
    """Canvas + annotation toolbar with pen, shapes, arrows, text, and callout notes."""

    def __init__(
        self,
        window: Adw.ApplicationWindow,
        config: AppConfig,
        on_toast: Callable[[str], None],
        on_saved: Optional[Callable[[Path], None]] = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._window = window
        self._config = config
        self._on_toast = on_toast
        self._on_saved = on_saved

        self._image_path: Optional[Path] = None
        self._saved_path: Optional[Path] = None
        self._surface: Optional[cairo.ImageSurface] = None
        self._img_w = 0
        self._img_h = 0

        self._annotations: List[Annotation] = []
        self._redo_stack: List[Annotation] = []
        self._active_draft: Optional[Annotation] = None
        self._selected_index: Optional[int] = None
        self._drag_last_img: Tuple[float, float] = (0.0, 0.0)

        self._tool = "pen"
        self._color = "#e01b24"
        self._thickness = 4.0
        self._font_size = 20.0
        self._fit_mode = True
        self._zoom = 1.0
        self._last_scroll_size: Tuple[int, int] = (0, 0)

        self._tool_buttons: dict[str, Gtk.ToggleButton] = {}
        self._swatch_buttons: dict[str, Gtk.Button] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        # Top annotation toolbar
        tool_bar = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=6,
            margin_top=8,
            margin_bottom=8,
            margin_start=12,
            margin_end=12,
        )
        tool_bar.add_css_class("toolbar")

        tools_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        tools_box.add_css_class("linked")
        tool_specs = (
            ("select", "edit-select-symbolic", "editor.tool_select"),
            ("pen", "document-edit-symbolic", "editor.tool_pen"),
            ("highlighter", "format-text-highlight-symbolic", "editor.tool_highlighter"),
            ("arrow", "go-next-symbolic", "editor.tool_arrow"),
            ("rect", "draw-rectangle-symbolic", "editor.tool_rect"),
            ("ellipse", "draw-ellipse-symbolic", "editor.tool_ellipse"),
            ("text", "format-text-rich-symbolic", "editor.tool_text"),
            ("callout", "mail-reply-sender-symbolic", "editor.tool_callout"),
        )
        first_btn: Optional[Gtk.ToggleButton] = None
        for tool_id, icon_name, tooltip_key in tool_specs:
            # Fallback icon names gracefully if theme lacks draw-rectangle/ellipse
            resolved_icon = self._resolve_icon(
                icon_name,
                {
                    "draw-rectangle-symbolic": "checkbox-symbolic",
                    "draw-ellipse-symbolic": "radio-symbolic",
                    "format-text-highlight-symbolic": "starred-symbolic",
                    "edit-select-symbolic": "pointer-mode-pin-symbolic",
                }.get(icon_name, "document-edit-symbolic"),
            )
            btn = Gtk.ToggleButton(tooltip_text=t(tooltip_key))
            btn.set_icon_name(resolved_icon)
            if first_btn is not None:
                btn.set_group(first_btn)
            else:
                first_btn = btn
            if tool_id == self._tool:
                btn.set_active(True)
            btn.connect("toggled", self._on_tool_toggled, tool_id)
            tools_box.append(btn)
            self._tool_buttons[tool_id] = btn
        tool_bar.append(tools_box)

        tool_bar.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))

        # Color swatches + custom color button
        swatch_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4, valign=Gtk.Align.CENTER)
        for name, hex_code in DEFAULT_PALETTE:
            sbtn = Gtk.Button(tooltip_text=name.capitalize())
            sbtn.add_css_class("color-swatch")
            if hex_code == self._color:
                sbtn.add_css_class("swatch-active")
            dot = Gtk.Box()
            dot.set_size_request(16, 16)
            css = Gtk.CssProvider()
            css.load_from_data(
                f"box {{ background-color: {hex_code}; border-radius: 999px; border: 1px solid alpha(@window_fg_color, 0.35); }}".encode()
            )
            dot.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            sbtn.set_child(dot)
            sbtn.connect("clicked", self._on_swatch_clicked, hex_code)
            swatch_box.append(sbtn)
            self._swatch_buttons[hex_code] = sbtn

        color_dialog = Gtk.ColorDialog()
        self._custom_color_btn = Gtk.ColorDialogButton(dialog=color_dialog, tooltip_text=t("editor.color"))
        rgba = Gdk.RGBA()
        rgba.parse(self._color)
        self._custom_color_btn.set_rgba(rgba)
        self._custom_color_btn.connect("notify::rgba", self._on_custom_color_changed)
        swatch_box.append(self._custom_color_btn)
        tool_bar.append(swatch_box)

        tool_bar.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))

        # Stroke width & font size selectors
        width_lbl = Gtk.Label(label=t("editor.thickness"))
        width_lbl.add_css_class("caption")
        width_lbl.add_css_class("dim-label")
        tool_bar.append(width_lbl)

        self._width_combo = Gtk.DropDown.new_from_strings(["2 px", "4 px", "7 px", "12 px", "18 px"])
        self._width_combo.set_selected(1)
        self._width_combo.connect("notify::selected", self._on_width_changed)
        tool_bar.append(self._width_combo)

        font_lbl = Gtk.Label(label=t("editor.font_size"))
        font_lbl.add_css_class("caption")
        font_lbl.add_css_class("dim-label")
        tool_bar.append(font_lbl)

        self._font_combo = Gtk.DropDown.new_from_strings(["14 pt", "18 pt", "22 pt", "28 pt", "36 pt"])
        self._font_combo.set_selected(1)
        self._font_combo.connect("notify::selected", self._on_font_changed)
        tool_bar.append(self._font_combo)

        spacer = Gtk.Box(hexpand=True)
        tool_bar.append(spacer)

        # Undo / Redo / Delete Selected / Clear
        edit_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        edit_box.add_css_class("linked")

        self._undo_btn = Gtk.Button(icon_name="edit-undo-symbolic", tooltip_text=t("editor.undo"))
        self._undo_btn.connect("clicked", lambda _b: self.undo())
        edit_box.append(self._undo_btn)

        self._redo_btn = Gtk.Button(icon_name="edit-redo-symbolic", tooltip_text=t("editor.redo"))
        self._redo_btn.connect("clicked", lambda _b: self.redo())
        edit_box.append(self._redo_btn)

        self._del_sel_btn = Gtk.Button(icon_name="edit-delete-symbolic", tooltip_text=t("editor.delete_selected"))
        self._del_sel_btn.connect("clicked", lambda _b: self.delete_selected())
        edit_box.append(self._del_sel_btn)

        self._clear_btn = Gtk.Button(icon_name="edit-clear-all-symbolic", tooltip_text=t("editor.clear"))
        self._clear_btn.connect("clicked", lambda _b: self.clear_annotations())
        edit_box.append(self._clear_btn)
        tool_bar.append(edit_box)

        self.append(tool_bar)
        self.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Main stack: empty state vs canvas
        self._stack = Gtk.Stack(vexpand=True, hexpand=True)

        empty_status = Adw.StatusPage(
            icon_name="document-edit-symbolic",
            title=t("editor.no_image_title"),
            description=t("editor.no_image_sub"),
        )
        open_btn = Gtk.Button(label=t("editor.open_image"), halign=Gtk.Align.CENTER)
        open_btn.add_css_class("pill")
        open_btn.add_css_class("suggested-action")
        open_btn.connect("clicked", lambda _b: self.prompt_open_image())
        empty_status.set_child(open_btn)
        self._stack.add_named(empty_status, "empty")

        self._scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        self._scroll.add_css_class("editor-canvas-bg")
        self._drawing = Gtk.DrawingArea()
        self._drawing.set_halign(Gtk.Align.CENTER)
        self._drawing.set_valign(Gtk.Align.CENTER)
        self._drawing.set_draw_func(self._on_draw)
        self._scroll.set_child(self._drawing)
        self._stack.add_named(self._scroll, "canvas")
        self.append(self._stack)

        # Canvas gestures & keyboard shortcuts
        drag = Gtk.GestureDrag()
        drag.set_button(1)
        drag.connect("drag-begin", self._on_canvas_drag_begin)
        drag.connect("drag-update", self._on_canvas_drag_update)
        drag.connect("drag-end", self._on_canvas_drag_end)
        self._drawing.add_controller(drag)

        self._scroll.get_hadjustment().connect("notify::page-size", lambda *_a: self._schedule_canvas_resize())
        self._scroll.get_vadjustment().connect("notify::page-size", lambda *_a: self._schedule_canvas_resize())
        self._scroll.connect("map", lambda *_a: self._schedule_canvas_resize())

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        # Drag-and-drop image into editor
        drop = Gtk.DropTarget.new(Gio.File, Gdk.DragAction.COPY)
        drop.connect("drop", self._on_drop_file)
        self.add_controller(drop)

        self.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Bottom action bar
        bottom = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=8,
            margin_top=8,
            margin_bottom=8,
            margin_start=12,
            margin_end=12,
        )

        self._info_label = Gtk.Label(xalign=0, hexpand=True)
        self._info_label.add_css_class("dim-label")
        self._info_label.add_css_class("caption")
        bottom.append(self._info_label)

        zoom_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        zoom_box.add_css_class("linked")
        self._btn_fit = Gtk.ToggleButton(label=t("editor.zoom_fit"), active=True)
        self._btn_100 = Gtk.ToggleButton(label=t("editor.zoom_100"), group=self._btn_fit)
        self._btn_fit.connect("toggled", self._on_zoom_mode_changed)
        zoom_box.append(self._btn_fit)
        zoom_box.append(self._btn_100)
        bottom.append(zoom_box)

        open_img_btn = Gtk.Button(label=t("editor.open_image"))
        open_img_btn.add_css_class("pill")
        open_img_btn.connect("clicked", lambda _b: self.prompt_open_image())
        bottom.append(open_img_btn)

        copy_btn = Gtk.Button(label=t("editor.btn_copy"))
        copy_btn.add_css_class("pill")
        copy_btn.connect("clicked", lambda _b: self.copy_to_clipboard())
        bottom.append(copy_btn)

        save_as_btn = Gtk.Button(label=t("editor.btn_save_as"))
        save_as_btn.add_css_class("pill")
        save_as_btn.connect("clicked", lambda _b: self.prompt_save_as())
        bottom.append(save_as_btn)

        save_btn = Gtk.Button(label=t("editor.btn_save"))
        save_btn.add_css_class("pill")
        save_btn.connect("clicked", lambda _b: self.save_to_file(copy_also=False))
        bottom.append(save_btn)

        save_copy_btn = Gtk.Button(label=t("editor.btn_save_copy"))
        save_copy_btn.add_css_class("pill")
        save_copy_btn.add_css_class("suggested-action")
        save_copy_btn.connect("clicked", lambda _b: self.save_to_file(copy_also=True))
        bottom.append(save_copy_btn)

        self.append(bottom)
        self._refresh_action_sensitivity()

    def _resolve_icon(self, preferred: str, fallback: str) -> str:
        display = Gdk.Display.get_default()
        if display is not None:
            theme = Gtk.IconTheme.get_for_display(display)
            if theme.has_icon(preferred):
                return preferred
            if theme.has_icon(fallback):
                return fallback
        return "document-edit-symbolic"

    def load_image(self, path: Path, saved_path: Optional[Path] = None) -> None:
        """Load an image into the annotation editor."""
        self._image_path = path
        self._saved_path = saved_path
        self._surface = load_cairo_surface(path)
        self._img_w = self._surface.get_width()
        self._img_h = self._surface.get_height()
        self._annotations.clear()
        self._redo_stack.clear()
        self._active_draft = None
        self._selected_index = None
        self._stack.set_visible_child_name("canvas")
        self._last_scroll_size = (0, 0)
        self._update_canvas_size()
        self._schedule_canvas_resize()
        self._update_info_label()
        self._refresh_action_sensitivity()
        self._drawing.queue_draw()

    def _schedule_canvas_resize(self) -> None:
        GLib.idle_add(lambda: (self._update_canvas_size(), False)[1])

    def _update_info_label(self) -> None:
        if self._surface is None:
            self._info_label.set_text("")
            return
        name = self._saved_path.name if self._saved_path else (self._image_path.name if self._image_path else "")
        self._info_label.set_text(f"{self._img_w} × {self._img_h} px · {name}")

    def _update_canvas_size(self) -> None:
        if self._surface is None or self._img_w <= 0 or self._img_h <= 0:
            return
        if self._fit_mode:
            scroll_w = self._scroll.get_width()
            scroll_h = self._scroll.get_height()
            if scroll_w < 80 or scroll_h < 80:
                scroll_w = max(scroll_w, self._window.get_width() - 32, 720)
                scroll_h = max(scroll_h, self._window.get_height() - 160, 480)
            self._last_scroll_size = (self._scroll.get_width(), self._scroll.get_height())
            avail_w = max(240, scroll_w - 28)
            avail_h = max(200, scroll_h - 28)
            self._zoom = min(1.0, avail_w / self._img_w, avail_h / self._img_h)
        else:
            self._zoom = 1.0
        disp_w = max(1, int(round(self._img_w * self._zoom)))
        disp_h = max(1, int(round(self._img_h * self._zoom)))
        if self._drawing.get_content_width() != disp_w or self._drawing.get_content_height() != disp_h:
            self._drawing.set_content_width(disp_w)
            self._drawing.set_content_height(disp_h)
            self._drawing.queue_draw()

    def _to_image_coords(self, wx: float, wy: float) -> Tuple[float, float]:
        z = max(0.05, self._zoom)
        return (
            max(0.0, min(float(self._img_w), wx / z)),
            max(0.0, min(float(self._img_h), wy / z)),
        )

    def _on_zoom_mode_changed(self, btn: Gtk.ToggleButton) -> None:
        self._fit_mode = btn.get_active()
        self._update_canvas_size()
        self._drawing.queue_draw()

    def _on_tool_toggled(self, btn: Gtk.ToggleButton, tool_id: str) -> None:
        if btn.get_active():
            self._tool = tool_id
            self._selected_index = None
            self._drawing.queue_draw()

    def _on_swatch_clicked(self, _btn: Gtk.Button, hex_code: str) -> None:
        self._color = hex_code
        for code, b in self._swatch_buttons.items():
            if code == hex_code:
                b.add_css_class("swatch-active")
            else:
                b.remove_css_class("swatch-active")
        rgba = Gdk.RGBA()
        if rgba.parse(hex_code):
            self._custom_color_btn.set_rgba(rgba)

    def _on_custom_color_changed(self, btn: Gtk.ColorDialogButton, _pspec: object) -> None:
        rgba = btn.get_rgba()
        self._color = "#{:02x}{:02x}{:02x}".format(
            int(round(rgba.red * 255)),
            int(round(rgba.green * 255)),
            int(round(rgba.blue * 255)),
        )
        for b in self._swatch_buttons.values():
            b.remove_css_class("swatch-active")

    def _on_width_changed(self, dd: Gtk.DropDown, _pspec: object) -> None:
        widths = (2.0, 4.0, 7.0, 12.0, 18.0)
        idx = dd.get_selected()
        if 0 <= idx < len(widths):
            self._thickness = widths[idx]

    def _on_font_changed(self, dd: Gtk.DropDown, _pspec: object) -> None:
        sizes = (14.0, 18.0, 22.0, 28.0, 36.0)
        idx = dd.get_selected()
        if 0 <= idx < len(sizes):
            self._font_size = sizes[idx]

    def _on_canvas_drag_begin(self, _drag: Gtk.GestureDrag, start_x: float, start_y: float) -> None:
        if self._surface is None:
            return
        ix, iy = self._to_image_coords(start_x, start_y)

        if self._tool == "select":
            self._selected_index = None
            for idx in range(len(self._annotations) - 1, -1, -1):
                if hit_test_annotation(self._annotations[idx], ix, iy):
                    self._selected_index = idx
                    break
            self._drag_last_img = (ix, iy)
            self._refresh_action_sensitivity()
            self._drawing.queue_draw()
            return

        if self._tool in ("pen", "highlighter"):
            self._active_draft = Annotation(
                kind=self._tool,
                color=self._color,
                thickness=self._thickness,
                points=[(ix, iy)],
            )
        elif self._tool in ("arrow", "rect", "ellipse", "callout"):
            self._active_draft = Annotation(
                kind=self._tool,
                color=self._color,
                thickness=self._thickness,
                font_size=self._font_size,
                x1=ix,
                y1=iy,
                x2=ix,
                y2=iy,
                text="..." if self._tool == "callout" else "",
            )
        elif self._tool == "text":
            self._prompt_text_popover(start_x, start_y, ix, iy, is_callout=False)
        self._drawing.queue_draw()

    def _on_canvas_drag_update(self, drag: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if self._surface is None:
            return
        ok, sx, sy = drag.get_start_point()
        if not ok:
            return
        ix, iy = self._to_image_coords(sx + offset_x, sy + offset_y)

        if self._tool == "select" and self._selected_index is not None:
            dx = ix - self._drag_last_img[0]
            dy = iy - self._drag_last_img[1]
            translate_annotation(self._annotations[self._selected_index], dx, dy)
            self._drag_last_img = (ix, iy)
            self._drawing.queue_draw()
            return

        if self._active_draft is None:
            return
        if self._active_draft.kind in ("pen", "highlighter"):
            self._active_draft.points.append((ix, iy))
        else:
            self._active_draft.x2 = ix
            self._active_draft.y2 = iy
        self._drawing.queue_draw()

    def _on_canvas_drag_end(self, drag: Gtk.GestureDrag, offset_x: float, offset_y: float) -> None:
        if self._surface is None or self._active_draft is None:
            return
        ok, sx, sy = drag.get_start_point()
        if not ok:
            self._active_draft = None
            return
        wx, wy = sx + offset_x, sy + offset_y
        ix, iy = self._to_image_coords(wx, wy)
        draft = self._active_draft
        self._active_draft = None

        if draft.kind == "callout":
            # If user only clicked without dragging, offset callout box nicely up-right
            if abs(ix - draft.x1) < 10 and abs(iy - draft.y1) < 10:
                draft.x2 = min(float(self._img_w - 60), draft.x1 + 90)
                draft.y2 = max(40.0, draft.y1 - 70)
            else:
                draft.x2 = ix
                draft.y2 = iy
            self._prompt_text_popover(
                draft.x2 * self._zoom,
                draft.y2 * self._zoom,
                draft.x1,
                draft.y1,
                is_callout=True,
                callout_box=(draft.x2, draft.y2),
            )
            self._drawing.queue_draw()
            return

        if draft.kind in ("arrow", "rect", "ellipse"):
            if abs(draft.x2 - draft.x1) < 3 and abs(draft.y2 - draft.y1) < 3:
                self._drawing.queue_draw()
                return

        self._commit_annotation(draft)

    def _prompt_text_popover(
        self,
        wx: float,
        wy: float,
        img_x: float,
        img_y: float,
        is_callout: bool,
        callout_box: Optional[Tuple[float, float]] = None,
    ) -> None:
        pop = Gtk.Popover()
        pop.set_parent(self._drawing)
        rect = Gdk.Rectangle()
        rect.x = int(round(max(4, min(self._drawing.get_width() - 4, wx))))
        rect.y = int(round(max(4, min(self._drawing.get_height() - 4, wy))))
        rect.width = 2
        rect.height = 2
        pop.set_pointing_to(rect)

        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=8,
            margin_top=10,
            margin_bottom=10,
            margin_start=10,
            margin_end=10,
        )
        title = Gtk.Label(
            label=t("editor.callout_prompt_title" if is_callout else "editor.text_prompt_title"),
            xalign=0,
        )
        title.add_css_class("heading")
        box.append(title)

        buf = Gtk.TextBuffer()
        tv = Gtk.TextView(buffer=buf, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        tv.set_size_request(240, 70)
        sc = Gtk.ScrolledWindow(min_content_height=70)
        sc.add_css_class("card")
        sc.set_child(tv)
        box.append(sc)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, halign=Gtk.Align.END)
        cancel_btn = Gtk.Button(label=t("editor.text_cancel"))
        cancel_btn.connect("clicked", lambda _b: pop.popdown())
        btn_row.append(cancel_btn)

        apply_btn = Gtk.Button(label=t("editor.text_apply"))
        apply_btn.add_css_class("suggested-action")

        def _apply(*_args: object) -> None:
            start, end = buf.get_bounds()
            txt = buf.get_text(start, end, False).strip()
            pop.popdown()
            if not txt:
                return
            if is_callout:
                bx, by = callout_box or (img_x + 90, max(40.0, img_y - 70))
                ann = Annotation(
                    kind="callout",
                    color=self._color,
                    thickness=self._thickness,
                    font_size=self._font_size,
                    x1=img_x,
                    y1=img_y,
                    x2=bx,
                    y2=by,
                    text=txt,
                )
            else:
                ann = Annotation(
                    kind="text",
                    color=self._color,
                    thickness=self._thickness,
                    font_size=self._font_size,
                    x1=img_x,
                    y1=img_y,
                    text=txt,
                )
            self._commit_annotation(ann)

        apply_btn.connect("clicked", _apply)
        btn_row.append(apply_btn)
        box.append(btn_row)

        key_ctrl = Gtk.EventControllerKey()

        def _on_pop_key(_c: Gtk.EventControllerKey, kv: int, _kc: int, st: Gdk.ModifierType) -> bool:
            if kv == Gdk.KEY_Return and (st & Gdk.ModifierType.CONTROL_MASK):
                _apply()
                return True
            if kv == Gdk.KEY_Escape:
                pop.popdown()
                return True
            return False

        key_ctrl.connect("key-pressed", _on_pop_key)
        tv.add_controller(key_ctrl)

        pop.set_child(box)
        pop.connect("closed", lambda p: p.unparent())
        pop.popup()
        tv.grab_focus()

    def _commit_annotation(self, ann: Annotation) -> None:
        self._annotations.append(ann)
        self._redo_stack.clear()
        self._selected_index = len(self._annotations) - 1
        self._refresh_action_sensitivity()
        self._drawing.queue_draw()

    def _on_draw(self, _area: Gtk.DrawingArea, ctx: cairo.Context, width: int, height: int) -> None:
        if self._surface is None or width <= 0 or height <= 0:
            return
        if self._fit_mode:
            cur_scroll = (self._scroll.get_width(), self._scroll.get_height())
            if cur_scroll[0] > 80 and cur_scroll != self._last_scroll_size:
                self._schedule_canvas_resize()
        ctx.save()
        ctx.scale(self._zoom, self._zoom)
        ctx.set_source_surface(self._surface, 0, 0)
        ctx.paint()

        render_annotations(ctx, self._annotations)
        if self._active_draft is not None:
            render_annotations(ctx, [self._active_draft])

        # Selection outline when Select/Move tool is active
        if self._tool == "select" and self._selected_index is not None and 0 <= self._selected_index < len(self._annotations):
            sel = self._annotations[self._selected_index]
            ctx.set_source_rgba(0.21, 0.52, 0.89, 0.85)
            ctx.set_dash([6.0, 4.0])
            ctx.set_line_width(2.0 / max(0.2, self._zoom))
            if sel.kind == "callout":
                ctx.arc(sel.x1, sel.y1, 7.0, 0, 6.283)
                ctx.stroke()
                ctx.rectangle(sel.x2 - 40, sel.y2 - 22, 80, 44)
                ctx.stroke()
            elif sel.kind == "text":
                ctx.rectangle(sel.x1 - 6, sel.y1 - 6, 120, sel.font_size * 1.5)
                ctx.stroke()
            elif not sel.points:
                lx = min(sel.x1, sel.x2) - 4
                ly = min(sel.y1, sel.y2) - 4
                lw = abs(sel.x2 - sel.x1) + 8
                lh = abs(sel.y2 - sel.y1) + 8
                ctx.rectangle(lx, ly, lw, lh)
                ctx.stroke()
        ctx.restore()

    def _on_key_pressed(self, _ctrl: Gtk.EventControllerKey, keyval: int, _kc: int, state: Gdk.ModifierType) -> bool:
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        if ctrl and keyval in (Gdk.KEY_z, Gdk.KEY_Z):
            if shift:
                self.redo()
            else:
                self.undo()
            return True
        if ctrl and keyval in (Gdk.KEY_y, Gdk.KEY_Y):
            self.redo()
            return True
        if ctrl and keyval in (Gdk.KEY_s, Gdk.KEY_S):
            if shift:
                self.prompt_save_as()
            else:
                self.save_to_file(copy_also=True)
            return True
        if ctrl and keyval in (Gdk.KEY_c, Gdk.KEY_C):
            self.copy_to_clipboard()
            return True
        if keyval in (Gdk.KEY_Delete, Gdk.KEY_BackSpace) and self._selected_index is not None:
            self.delete_selected()
            return True
        return False

    def undo(self) -> None:
        if self._annotations:
            self._redo_stack.append(self._annotations.pop())
            self._selected_index = None
            self._refresh_action_sensitivity()
            self._drawing.queue_draw()

    def redo(self) -> None:
        if self._redo_stack:
            self._annotations.append(self._redo_stack.pop())
            self._selected_index = len(self._annotations) - 1
            self._refresh_action_sensitivity()
            self._drawing.queue_draw()

    def delete_selected(self) -> None:
        if self._selected_index is not None and 0 <= self._selected_index < len(self._annotations):
            self._annotations.pop(self._selected_index)
            self._selected_index = None
            self._refresh_action_sensitivity()
            self._drawing.queue_draw()

    def clear_annotations(self) -> None:
        if self._annotations:
            self._annotations.clear()
            self._redo_stack.clear()
            self._selected_index = None
            self._refresh_action_sensitivity()
            self._drawing.queue_draw()

    def _refresh_action_sensitivity(self) -> None:
        has_img = self._surface is not None
        self._undo_btn.set_sensitive(has_img and bool(self._annotations))
        self._redo_btn.set_sensitive(has_img and bool(self._redo_stack))
        self._del_sel_btn.set_sensitive(has_img and self._selected_index is not None)
        self._clear_btn.set_sensitive(has_img and bool(self._annotations))

    def _render_to_temp_or_target(self, target: Path, fmt: str = "png") -> Path:
        assert self._image_path is not None
        return export_annotated_image(self._image_path, self._annotations, target, file_format=fmt)

    def copy_to_clipboard(self) -> None:
        if self._image_path is None:
            return
        import tempfile, os

        fd, tmp_name = tempfile.mkstemp(prefix="pinguin_knips_clip_", suffix=".png")
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            self._render_to_temp_or_target(tmp_path, fmt="png")
            if copy_image_to_clipboard(tmp_path, persist_cli=True):
                self._on_toast(t("editor.copied_toast"))
        finally:
            tmp_path.unlink(missing_ok=True)

    def save_to_file(self, copy_also: bool = False) -> None:
        if self._image_path is None:
            return
        target = self._saved_path or build_output_path(self._config)
        fmt = "jpeg" if target.suffix.lower() in (".jpg", ".jpeg") else self._config.file_format
        self._render_to_temp_or_target(target, fmt=fmt)
        self._saved_path = target
        self._update_info_label()

        if copy_also:
            copy_image_to_clipboard(target, persist_cli=True)
            self._on_toast(t("editor.save_copy_toast", name=target.name))
        else:
            self._on_toast(t("editor.saved_toast", name=target.name))

        if self._on_saved:
            self._on_saved(target)

    def prompt_save_as(self) -> None:
        if self._image_path is None:
            return
        dialog = Gtk.FileDialog(title=t("editor.btn_save_as"))
        save_dir = self._config.get_save_path()
        if save_dir.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(save_dir)))
        default_name = (self._saved_path or build_output_path(self._config)).name
        dialog.set_initial_name(default_name)
        dialog.save(self._window, None, self._on_save_as_done)

    def _on_save_as_done(self, dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
        try:
            gfile = dialog.save_finish(res)
        except GLib.Error:
            return
        if gfile and gfile.get_path():
            target = Path(gfile.get_path())
            fmt = "jpeg" if target.suffix.lower() in (".jpg", ".jpeg") else "png"
            self._render_to_temp_or_target(target, fmt=fmt)
            self._saved_path = target
            self._update_info_label()
            copy_image_to_clipboard(target, persist_cli=True)
            self._on_toast(t("editor.save_copy_toast", name=target.name))
            if self._on_saved:
                self._on_saved(target)

    def prompt_open_image(self) -> None:
        dialog = Gtk.FileDialog(title=t("editor.open_image"))
        flt = Gtk.FileFilter()
        flt.set_name("Images (PNG, JPG, WebP)")
        for pat in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
            flt.add_pattern(pat)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dialog.set_filters(filters)
        dialog.set_default_filter(flt)
        save_dir = self._config.get_save_path()
        if save_dir.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(save_dir)))
        dialog.open(self._window, None, self._on_open_image_done)

    def _on_open_image_done(self, dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
        try:
            gfile = dialog.open_finish(res)
        except GLib.Error:
            return
        if gfile and gfile.get_path():
            p = Path(gfile.get_path())
            self.load_image(p, saved_path=p)

    def _on_drop_file(self, _target: Gtk.DropTarget, value: object, _x: float, _y: float) -> bool:
        if isinstance(value, Gio.File) and value.get_path():
            p = Path(value.get_path())
            if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                self.load_image(p, saved_path=p)
                return True
        return False
