"""Preferences / Settings view for PinguinShot."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Tuple

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from ..capture import get_monitors_info  # noqa: E402
from ..config import AppConfig, save_config  # noqa: E402
from ..i18n import t  # noqa: E402
from ..shortcuts import get_pinguin_gnome_sync_status, sync_pinguin_shortcuts_to_gnome  # noqa: E402


class SettingsView(Gtk.Box):
    """Settings page for storage path, clipboard, editor auto-open, and multi-monitor fullscreen."""

    def __init__(
        self,
        window: Adw.ApplicationWindow,
        config: AppConfig,
        on_toast: Callable[[str], None],
        on_config_changed: Callable[[], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._window = window
        self._config = config
        self._on_toast = on_toast
        self._on_config_changed = on_config_changed
        self._monitor_options: List[Tuple[str, str]] = []
        self._build_ui()

    def _build_ui(self) -> None:
        page = Adw.PreferencesPage()
        self.append(page)

        # 1. Storage & Output
        storage_grp = Adw.PreferencesGroup(title=GLib.markup_escape_text(t("settings.storage_group")))

        self._dir_row = Adw.ActionRow(
            title=GLib.markup_escape_text(t("settings.save_dir")),
            subtitle=GLib.markup_escape_text(str(self._config.get_save_path())),
        )
        choose_btn = Gtk.Button(label=t("settings.choose_folder"), valign=Gtk.Align.CENTER)
        choose_btn.add_css_class("pill")
        choose_btn.connect("clicked", self._on_choose_folder)
        self._dir_row.add_suffix(choose_btn)
        storage_grp.add(self._dir_row)

        formats = ["png", "jpeg"]
        fmt_row = Adw.ComboRow(
            title=GLib.markup_escape_text(t("settings.file_format")),
            model=Gtk.StringList.new(["PNG", "JPEG"]),
        )
        fmt_row.set_selected(0 if self._config.file_format == "png" else 1)
        fmt_row.connect(
            "notify::selected",
            lambda r, _p: self._update_cfg(file_format=formats[r.get_selected()]),
        )
        storage_grp.add(fmt_row)

        sw_auto_save = Adw.SwitchRow(
            title=GLib.markup_escape_text(t("settings.auto_save")),
            subtitle=GLib.markup_escape_text(t("settings.auto_save_sub")),
            active=self._config.auto_save_capture,
        )
        sw_auto_save.connect("notify::active", lambda sw, _p: self._update_cfg(auto_save_capture=sw.get_active()))
        storage_grp.add(sw_auto_save)

        sw_clip = Adw.SwitchRow(
            title=GLib.markup_escape_text(t("settings.copy_clipboard")),
            subtitle=GLib.markup_escape_text(t("settings.copy_clipboard_sub")),
            active=self._config.copy_to_clipboard,
        )
        sw_clip.connect("notify::active", lambda sw, _p: self._update_cfg(copy_to_clipboard=sw.get_active()))
        storage_grp.add(sw_clip)

        sw_editor = Adw.SwitchRow(
            title=GLib.markup_escape_text(t("settings.open_editor")),
            subtitle=GLib.markup_escape_text(t("settings.open_editor_sub")),
            active=self._config.open_editor_after_capture,
        )
        sw_editor.connect("notify::active", lambda sw, _p: self._update_cfg(open_editor_after_capture=sw.get_active()))
        storage_grp.add(sw_editor)
        page.add(storage_grp)

        # 2. Capture & Multi-Monitor
        cap_grp = Adw.PreferencesGroup(title=GLib.markup_escape_text(t("settings.capture_group")))

        self._monitor_options = [
            ("all", t("settings.monitor_all")),
            ("current", t("settings.monitor_current")),
            ("primary", t("settings.monitor_primary")),
        ]
        for mon in get_monitors_info():
            self._monitor_options.append((f"monitor:{mon.index}", mon.label))

        mon_row = Adw.ComboRow(
            title=GLib.markup_escape_text(t("settings.monitor_mode")),
            model=Gtk.StringList.new([lbl for _k, lbl in self._monitor_options]),
        )
        sel_idx = 0
        for idx, (key, _lbl) in enumerate(self._monitor_options):
            if key == self._config.fullscreen_monitor_mode:
                sel_idx = idx
                break
        mon_row.set_selected(sel_idx)
        mon_row.connect("notify::selected", self._on_monitor_changed)
        cap_grp.add(mon_row)

        win_modes = ["overlay", "portal"]
        win_row = Adw.ComboRow(
            title=GLib.markup_escape_text(t("settings.window_mode")),
            model=Gtk.StringList.new([
                t("settings.window_mode_overlay"),
                t("settings.window_mode_portal"),
            ]),
        )
        win_row.set_selected(0 if self._config.window_capture_mode == "overlay" else 1)
        win_row.connect(
            "notify::selected",
            lambda r, _p: self._update_cfg(window_capture_mode=win_modes[r.get_selected()]),
        )
        cap_grp.add(win_row)

        sw_cursor = Adw.SwitchRow(
            title=GLib.markup_escape_text(t("settings.include_cursor")),
            subtitle=GLib.markup_escape_text(t("settings.include_cursor_sub")),
            active=self._config.include_cursor,
        )
        sw_cursor.connect("notify::active", lambda sw, _p: self._update_cfg(include_cursor=sw.get_active()))
        cap_grp.add(sw_cursor)

        sw_hide = Adw.SwitchRow(
            title=GLib.markup_escape_text(t("settings.hide_window")),
            subtitle=GLib.markup_escape_text(t("settings.hide_window_sub")),
            active=self._config.hide_main_window,
        )
        sw_hide.connect("notify::active", lambda sw, _p: self._update_cfg(hide_main_window=sw.get_active()))
        cap_grp.add(sw_hide)

        delay_row = Adw.SpinRow.new_with_range(0, 10, 1)
        delay_row.set_title(GLib.markup_escape_text(t("settings.delay")))
        delay_row.set_value(round(self._config.capture_delay_ms / 1000.0))
        delay_row.connect(
            "notify::value",
            lambda r, _p: self._update_cfg(capture_delay_ms=int(r.get_value()) * 1000),
        )
        cap_grp.add(delay_row)
        page.add(cap_grp)

        # 3. Shortcut Integration
        sc_grp = Adw.PreferencesGroup(title=GLib.markup_escape_text(t("settings.shortcuts_group")))
        gnome_ok, synced = get_pinguin_gnome_sync_status(self._config)
        status_text = (
            t("shortcuts.sync_ok") if (gnome_ok and synced) else (t("shortcuts.sync_needed") if gnome_ok else t("shortcuts.sync_unsupported"))
        )
        self._sync_row = Adw.ActionRow(
            title=GLib.markup_escape_text(t("settings.shortcuts_sync")),
            subtitle=GLib.markup_escape_text(f"{t('settings.shortcuts_sync_sub')} ({status_text})"),
        )
        sync_btn = Gtk.Button(label=t("shortcuts.sync_btn"), valign=Gtk.Align.CENTER)
        sync_btn.add_css_class("pill")
        sync_btn.add_css_class("suggested-action")
        sync_btn.set_sensitive(gnome_ok)
        sync_btn.connect("clicked", self._on_sync_clicked)
        self._sync_row.add_suffix(sync_btn)
        sc_grp.add(self._sync_row)

        setup_row = Adw.ActionRow(
            title=GLib.markup_escape_text(t("setup.title")),
            subtitle=GLib.markup_escape_text(t("setup.portal_desc")),
        )
        setup_btn = Gtk.Button(label=t("capture.setup_banner_btn"), valign=Gtk.Align.CENTER)
        setup_btn.add_css_class("pill")
        setup_btn.connect("clicked", lambda _b: self._window.open_setup() if hasattr(self._window, "open_setup") else None)
        setup_row.add_suffix(setup_btn)
        sc_grp.add(setup_row)
        page.add(sc_grp)

    def _update_cfg(self, **kwargs: object) -> None:
        for k, v in kwargs.items():
            setattr(self._config, k, v)
        save_config(self._config)
        self._on_config_changed()

    def _on_monitor_changed(self, row: Adw.ComboRow, _p: object) -> None:
        idx = row.get_selected()
        if 0 <= idx < len(self._monitor_options):
            self._update_cfg(fullscreen_monitor_mode=self._monitor_options[idx][0])

    def _on_choose_folder(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title=t("settings.save_dir"))
        cur = self._config.get_save_path()
        if cur.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(cur)))
        dialog.select_folder(self._window, None, self._on_folder_picked)

    def _on_folder_picked(self, dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
        try:
            gfile = dialog.select_folder_finish(res)
        except GLib.Error:
            return
        if gfile and gfile.get_path():
            new_path = str(Path(gfile.get_path()))
            self._dir_row.set_subtitle(GLib.markup_escape_text(new_path))
            self._update_cfg(save_dir=new_path)

    def _on_sync_clicked(self, _btn: Gtk.Button) -> None:
        if sync_pinguin_shortcuts_to_gnome(self._config):
            self._sync_row.set_subtitle(
                GLib.markup_escape_text(f"{t('settings.shortcuts_sync_sub')} ({t('shortcuts.sync_ok')})")
            )
            self._on_toast(t("shortcuts.synced_toast"))
            self._on_config_changed()
