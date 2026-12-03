"""Capture dashboard view with quick capture buttons, options, and recent screenshots."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable, List

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from .. import APP_ID  # noqa: E402
from ..capture import copy_image_to_clipboard  # noqa: E402
from ..config import AppConfig, save_config  # noqa: E402
from ..i18n import get_language, t  # noqa: E402
from ..permissions import check_portal_screenshot_permission, check_shortcuts_readiness  # noqa: E402
from ..shortcuts import format_accelerator_display  # noqa: E402


class CaptureView(Gtk.Box):
    """Home dashboard for launching captures and managing recent screenshots."""

    def __init__(
        self,
        window: Adw.ApplicationWindow,
        config: AppConfig,
        on_capture: Callable[[str], None],
        on_open_editor: Callable[[Path], None],
        on_open_support: Callable[[], None],
        on_toast: Callable[[str], None],
        on_open_setup: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._window = window
        self._config = config
        self._on_capture = on_capture
        self._on_open_editor = on_open_editor
        self._on_open_support = on_open_support
        self._on_toast = on_toast
        self._on_open_setup = on_open_setup

        self._shortcut_pills: dict[str, Gtk.Label] = {}
        self._recent_rows: List[Gtk.Widget] = []
        self._build_ui()

    def _build_ui(self) -> None:
        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        clamp = Adw.Clamp(maximum_size=820, margin_top=18, margin_bottom=22, margin_start=20, margin_end=20)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        clamp.set_child(vbox)
        scroll.set_child(clamp)
        self.append(scroll)

        # Setup / permissions banner when portal or GNOME shortcuts aren't ready yet
        portal_ok, _ = check_portal_screenshot_permission()
        sc_ok, _cnt, _names = check_shortcuts_readiness(self._config)
        self._sync_banner = Adw.Banner(
            title=t("capture.setup_banner_title"),
            button_label=t("capture.setup_banner_btn"),
            revealed=(not portal_ok or not sc_ok),
        )
        self._sync_banner.connect("button-clicked", self._on_sync_clicked)
        vbox.append(self._sync_banner)

        # Hero header card
        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        hero.add_css_class("card")
        hero.add_css_class("hero-card")

        icon_img = Gtk.Image.new_from_icon_name(APP_ID)
        icon_img.set_pixel_size(64)
        hero.append(icon_img)

        hero_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        title_lbl = Gtk.Label(label=t("capture.hero_title"), xalign=0)
        title_lbl.add_css_class("title-2")
        hero_text.append(title_lbl)

        sub_lbl = Gtk.Label(label=t("capture.hero_subtitle"), xalign=0, wrap=True)
        sub_lbl.add_css_class("dim-label")
        hero_text.append(sub_lbl)
        hero.append(hero_text)

        open_img_btn = Gtk.Button(label=t("editor.open_image"), valign=Gtk.Align.CENTER)
        open_img_btn.add_css_class("pill")
        open_img_btn.connect("clicked", lambda _b: self._prompt_open_file())
        hero.append(open_img_btn)
        vbox.append(hero)

        # 3 primary capture mode cards
        modes_grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12, homogeneous=True)
        lang = get_language()
        cards = (
            ("fullscreen", "video-display-symbolic", t("capture.btn_fullscreen"), t("capture.btn_fullscreen_sub"), self._config.shortcut_fullscreen, True),
            ("area", "selection-mode-symbolic", t("capture.btn_area"), t("capture.btn_area_sub"), self._config.shortcut_area, True),
            ("window", "focus-windows-symbolic", t("capture.btn_window"), t("capture.btn_window_sub"), self._config.shortcut_window, False),
        )
        for mode, icon_name, label, sub, accel, _accent in cards:
            btn = Gtk.Button()
            btn.add_css_class("card")
            btn.add_css_class("capture-mode-btn")
            card_box = Gtk.Box(
                orientation=Gtk.Orientation.VERTICAL,
                spacing=8,
                halign=Gtk.Align.CENTER,
                margin_top=16,
                margin_bottom=16,
                margin_start=12,
                margin_end=12,
            )
            ic = Gtk.Image.new_from_icon_name(icon_name)
            ic.set_pixel_size(36)
            card_box.append(ic)

            lbl = Gtk.Label(label=label)
            lbl.add_css_class("title-4")
            card_box.append(lbl)

            sub_l = Gtk.Label(label=sub, wrap=True, justify=Gtk.Justification.CENTER)
            sub_l.add_css_class("caption")
            sub_l.add_css_class("dim-label")
            card_box.append(sub_l)

            pill = Gtk.Label(label=format_accelerator_display(accel, lang))
            pill.add_css_class("format-pill")
            card_box.append(pill)
            self._shortcut_pills[mode] = pill

            btn.set_child(card_box)
            btn.connect("clicked", lambda _b, m=mode: self._on_capture(m))
            modes_grid.append(btn)
        vbox.append(modes_grid)

        # Quick options strip
        quick_group = Adw.PreferencesGroup()
        delay_row = Adw.ComboRow(
            title=GLib.markup_escape_text(t("capture.quick_delay")),
            model=Gtk.StringList.new([
                t("capture.delay_0"),
                t("capture.delay_1"),
                t("capture.delay_3"),
                t("capture.delay_5"),
            ]),
        )
        delay_values = (0, 1000, 3000, 5000)
        cur_delay = self._config.capture_delay_ms
        best_idx = min(range(len(delay_values)), key=lambda i: abs(delay_values[i] - cur_delay))
        delay_row.set_selected(best_idx)
        delay_row.connect("notify::selected", lambda row, _p: self._set_delay(delay_values[row.get_selected()]))
        quick_group.add(delay_row)

        sw_clip = Adw.SwitchRow(
            title=GLib.markup_escape_text(t("capture.quick_clipboard")),
            active=self._config.copy_to_clipboard,
        )
        sw_clip.connect("notify::active", self._on_toggle_clipboard)
        quick_group.add(sw_clip)

        sw_ed = Adw.SwitchRow(
            title=GLib.markup_escape_text(t("capture.quick_editor")),
            active=self._config.open_editor_after_capture,
        )
        sw_ed.connect("notify::active", self._on_toggle_editor)
        quick_group.add(sw_ed)
        vbox.append(quick_group)

        # Recent screenshots header + list
        rec_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        rec_title = Gtk.Label(label=t("capture.recent_title"), xalign=0, hexpand=True)
        rec_title.add_css_class("heading")
        rec_header.append(rec_title)

        open_dir_btn = Gtk.Button(label=t("capture.open_folder"))
        open_dir_btn.add_css_class("flat")
        open_dir_btn.connect("clicked", lambda _b: self._open_save_folder())
        rec_header.append(open_dir_btn)
        vbox.append(rec_header)

        self._recent_group = Adw.PreferencesGroup()
        vbox.append(self._recent_group)
        self.refresh_recent()

        # Drag & drop image hint
        drop = Gtk.DropTarget.new(Gio.File, Gdk.DragAction.COPY)
        drop.connect("drop", self._on_drop_file)
        self.add_controller(drop)

        drop_lbl = Gtk.Label(label=t("capture.drop_hint"), justify=Gtk.Justification.CENTER)
        drop_lbl.add_css_class("caption")
        drop_lbl.add_css_class("dim-label")
        vbox.append(drop_lbl)

        # Subtle Buy Me a Coffee link
        support_btn = Gtk.Button(label=f"☕  {t('support.subtle')}", halign=Gtk.Align.CENTER)
        support_btn.add_css_class("flat")
        support_btn.add_css_class("support-subtle")
        support_btn.connect("clicked", lambda _b: self._on_open_support())
        vbox.append(support_btn)

    def _on_sync_clicked(self, _banner: Adw.Banner) -> None:
        if self._on_open_setup is not None:
            self._on_open_setup()

    def refresh_shortcut_labels(self) -> None:
        lang = get_language()
        for mode in ("fullscreen", "area", "window"):
            if mode in self._shortcut_pills:
                self._shortcut_pills[mode].set_text(
                    format_accelerator_display(self._config.get_shortcut(mode), lang)
                )
        portal_ok, _ = check_portal_screenshot_permission()
        sc_ok, _cnt, _names = check_shortcuts_readiness(self._config)
        self._sync_banner.set_revealed(not portal_ok or not sc_ok)

    def refresh_recent(self) -> None:
        for row in self._recent_rows:
            self._recent_group.remove(row)
        self._recent_rows.clear()

        save_dir = self._config.get_save_path()
        files: List[Path] = []
        if save_dir.is_dir():
            candidates = [
                p
                for p in save_dir.iterdir()
                if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
            ]
            candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            files = candidates[:10]

        if not files:
            empty_row = Adw.ActionRow(title=GLib.markup_escape_text(t("capture.recent_empty")))
            self._recent_group.add(empty_row)
            self._recent_rows.append(empty_row)
            return

        for path in files:
            stat = path.stat()
            dt = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")
            size_kb = max(1, stat.st_size // 1024)
            row = Adw.ActionRow(
                title=GLib.markup_escape_text(path.name),
                subtitle=GLib.markup_escape_text(f"{dt} · {size_kb} KB"),
            )

            thumb = Gtk.Picture.new_for_filename(str(path))
            thumb.set_size_request(52, 36)
            thumb.set_can_shrink(True)
            thumb.set_content_fit(Gtk.ContentFit.COVER)
            thumb.add_css_class("icon-rounded")
            row.add_prefix(thumb)

            edit_btn = Gtk.Button(label=t("capture.recent_edit"), valign=Gtk.Align.CENTER)
            edit_btn.add_css_class("pill")
            edit_btn.connect("clicked", lambda _b, p=path: self._on_open_editor(p))
            row.add_suffix(edit_btn)

            copy_btn = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text=t("capture.recent_copy"), valign=Gtk.Align.CENTER)
            copy_btn.add_css_class("flat")
            copy_btn.connect("clicked", lambda _b, p=path: self._copy_file(p))
            row.add_suffix(copy_btn)

            del_btn = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text=t("capture.recent_delete"), valign=Gtk.Align.CENTER)
            del_btn.add_css_class("flat")
            del_btn.connect("clicked", lambda _b, p=path: self._delete_file(p))
            row.add_suffix(del_btn)

            self._recent_group.add(row)
            self._recent_rows.append(row)

    def _copy_file(self, path: Path) -> None:
        if copy_image_to_clipboard(path, persist_cli=True):
            self._on_toast(t("capture.copied_toast"))

    def _delete_file(self, path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
            self.refresh_recent()
        except Exception:
            pass

    def _set_delay(self, ms: int) -> None:
        self._config.capture_delay_ms = ms
        save_config(self._config)

    def _on_toggle_clipboard(self, sw: Adw.SwitchRow, _p: object) -> None:
        self._config.copy_to_clipboard = sw.get_active()
        save_config(self._config)

    def _on_toggle_editor(self, sw: Adw.SwitchRow, _p: object) -> None:
        self._config.open_editor_after_capture = sw.get_active()
        save_config(self._config)

    def _open_save_folder(self) -> None:
        save_dir = self._config.get_save_path()
        save_dir.mkdir(parents=True, exist_ok=True)
        try:
            launcher = Gtk.FileLauncher.new(Gio.File.new_for_path(str(save_dir)))
            launcher.launch(self._window, None, None)
        except Exception:
            pass

    def _prompt_open_file(self) -> None:
        dialog = Gtk.FileDialog(title=t("editor.open_image"))
        flt = Gtk.FileFilter()
        flt.set_name("Images (PNG, JPG, WebP)")
        for pat in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
            flt.add_pattern(pat)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dialog.set_filters(filters)
        dialog.set_default_filter(flt)
        dialog.open(self._window, None, self._on_file_picked)

    def _on_file_picked(self, dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
        try:
            gfile = dialog.open_finish(res)
        except GLib.Error:
            return
        if gfile and gfile.get_path():
            self._on_open_editor(Path(gfile.get_path()))

    def _on_drop_file(self, _target: Gtk.DropTarget, value: object, _x: float, _y: float) -> bool:
        if isinstance(value, Gio.File) and value.get_path():
            p = Path(value.get_path())
            if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                self._on_open_editor(p)
                return True
        return False
