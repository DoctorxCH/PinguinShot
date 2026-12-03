"""Scanned system & app keyboard shortcuts manager view."""

from __future__ import annotations

from typing import Callable, List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from ..config import AppConfig, save_config  # noqa: E402
from ..i18n import get_language, t  # noqa: E402
from ..shortcuts import (  # noqa: E402
    ShortcutEntry,
    create_custom_gnome_shortcut,
    delete_custom_gnome_shortcut,
    disable_shortcut,
    enable_shortcut,
    format_accelerator_display,
    reset_shortcut,
    scan_all_shortcuts,
    set_shortcut_accelerators,
    sync_pinguin_shortcuts_to_gnome,
)
from .dialogs import NewCustomShortcutDialog, ShortcutCaptureDialog  # noqa: E402


class ShortcutsView(Gtk.Box):
    """Manage PinguinKnips capture hotkeys and all scanned system/app shortcuts."""

    def __init__(
        self,
        window: Adw.ApplicationWindow,
        config: AppConfig,
        on_toast: Callable[[str], None],
        on_pinguin_shortcuts_changed: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._window = window
        self._config = config
        self._on_toast = on_toast
        self._on_pinguin_shortcuts_changed = on_pinguin_shortcuts_changed

        self._entries: List[ShortcutEntry] = []
        self._pinguin_rows: List[Gtk.Widget] = []
        self._scan_rows: List[Gtk.Widget] = []
        self._filter_cat = "all"
        self._search_text = ""

        self._build_ui()
        self.rescan()

    def _build_ui(self) -> None:
        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        clamp = Adw.Clamp(maximum_size=880, margin_top=16, margin_bottom=22, margin_start=18, margin_end=18)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        clamp.set_child(vbox)
        scroll.set_child(clamp)
        self.append(scroll)

        # PinguinKnips Shortcuts Group
        ping_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ping_title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        ptitle = Gtk.Label(label=t("shortcuts.pinguin_group"), xalign=0)
        ptitle.add_css_class("heading")
        psub = Gtk.Label(label=t("shortcuts.pinguin_desc"), xalign=0, wrap=True)
        psub.add_css_class("caption")
        psub.add_css_class("dim-label")
        ping_title_box.append(ptitle)
        ping_title_box.append(psub)
        ping_header.append(ping_title_box)

        sync_btn = Gtk.Button(label=t("shortcuts.sync_btn"), valign=Gtk.Align.CENTER)
        sync_btn.add_css_class("pill")
        sync_btn.add_css_class("suggested-action")
        sync_btn.connect("clicked", self._on_sync_gnome)
        ping_header.append(sync_btn)
        vbox.append(ping_header)

        self._pinguin_group = Adw.PreferencesGroup()
        vbox.append(self._pinguin_group)

        # Scanned System & App Shortcuts Controls
        scan_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        scan_title = Gtk.Label(label=t("shortcuts.scan_group"), xalign=0, hexpand=True)
        scan_title.add_css_class("heading")
        scan_top.append(scan_title)

        add_btn = Gtk.Button(label=f"+ {t('shortcuts.add_custom')}")
        add_btn.add_css_class("pill")
        add_btn.connect("clicked", self._on_add_custom)
        scan_top.append(add_btn)

        rescan_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text=t("shortcuts.rescan"))
        rescan_btn.add_css_class("pill")
        rescan_btn.connect("clicked", lambda _b: self.rescan())
        scan_top.append(rescan_btn)
        vbox.append(scan_top)

        self._summary_label = Gtk.Label(xalign=0)
        self._summary_label.add_css_class("caption")
        self._summary_label.add_css_class("dim-label")
        vbox.append(self._summary_label)

        # Search + Category filter bar
        filter_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        search = Gtk.SearchEntry(placeholder_text=t("shortcuts.search_placeholder"), hexpand=True)
        search.connect("search-changed", self._on_search_changed)
        filter_bar.append(search)

        self._filter_cats = [
            ("all", t("shortcuts.filter_all")),
            ("conflicts", t("shortcuts.filter_conflicts")),
            ("screenshot", t("shortcuts.filter_screenshot")),
            ("window", t("shortcuts.filter_window")),
            ("system", t("shortcuts.filter_system")),
            ("custom", t("shortcuts.filter_custom")),
            ("app", t("shortcuts.filter_app")),
        ]
        self._filter_dd = Gtk.DropDown.new_from_strings([lbl for _k, lbl in self._filter_cats])
        self._filter_dd.connect("notify::selected", self._on_filter_changed)
        filter_bar.append(self._filter_dd)
        vbox.append(filter_bar)

        self._scan_group = Adw.PreferencesGroup()
        vbox.append(self._scan_group)

    def rescan(self) -> None:
        self._entries = scan_all_shortcuts(self._config)
        self._populate()

    def _populate(self) -> None:
        for row in self._pinguin_rows:
            self._pinguin_group.remove(row)
        self._pinguin_rows.clear()
        for row in self._scan_rows:
            self._scan_group.remove(row)
        self._scan_rows.clear()

        lang = get_language()

        # 1. PinguinKnips rows
        for entry in self._entries:
            if entry.source == "pinguin-knips":
                row = self._build_entry_row(entry, lang, is_pinguin=True)
                self._pinguin_group.add(row)
                self._pinguin_rows.append(row)

        # 2. Scanned rows (exclude pinguin-knips config rows and synced pinguin-knips custom entries to avoid clutter)
        scanned = [
            e
            for e in self._entries
            if e.source != "pinguin-knips"
            and not (e.source == "gnome-custom" and "pinguin-knips-" in e.custom_path)
        ]

        active_count = sum(1 for e in scanned if e.enabled)
        conflict_count = sum(1 for e in self._entries if e.conflicts_with)
        self._summary_label.set_text(
            t(
                "shortcuts.scan_summary",
                total=len(scanned),
                active=active_count,
                conflicts=conflict_count,
            )
        )

        q = self._search_text.lower().strip()
        for entry in scanned:
            if self._filter_cat == "conflicts" and not entry.conflicts_with:
                continue
            if self._filter_cat in ("screenshot", "window", "custom", "app") and entry.category != self._filter_cat:
                continue
            if self._filter_cat == "system" and entry.category not in ("system", "media"):
                continue

            if q:
                haystack = " ".join([
                    entry.name,
                    entry.description,
                    entry.source,
                    entry.command,
                    " ".join(entry.accelerators),
                    " ".join(format_accelerator_display(a, lang) for a in entry.accelerators),
                ]).lower()
                if q not in haystack:
                    continue

            row = self._build_entry_row(entry, lang, is_pinguin=False)
            self._scan_group.add(row)
            self._scan_rows.append(row)

    def _build_entry_row(self, entry: ShortcutEntry, lang: str, is_pinguin: bool) -> Adw.ActionRow:
        sub_parts = [entry.source]
        if entry.command:
            sub_parts.append(entry.command)
        elif entry.description and entry.description != entry.name:
            sub_parts.append(entry.description)

        row = Adw.ActionRow(
            title=GLib.markup_escape_text(entry.name),
            subtitle=GLib.markup_escape_text(" · ".join(sub_parts)[:140]),
        )

        # Conflict badge
        if entry.conflicts_with:
            c_lbl = Gtk.Label(
                label=t("shortcuts.conflict_badge", names=", ".join(entry.conflicts_with[:2])),
                valign=Gtk.Align.CENTER,
            )
            c_lbl.add_css_class("compat-pill")
            c_lbl.add_css_class("compat-warn")
            row.add_suffix(c_lbl)

        # Keybinding pill
        if entry.enabled:
            disp = ", ".join(format_accelerator_display(a, lang) for a in entry.accelerators)
            pill = Gtk.Label(label=disp, valign=Gtk.Align.CENTER)
            pill.add_css_class("format-pill")
        else:
            pill = Gtk.Label(label=t("shortcuts.disabled_badge"), valign=Gtk.Align.CENTER)
            pill.add_css_class("compat-pill")
            pill.add_css_class("compat-warn")
        row.add_suffix(pill)

        if not entry.editable:
            ro = Gtk.Label(label=t("shortcuts.readonly_badge"), valign=Gtk.Align.CENTER)
            ro.add_css_class("caption")
            ro.add_css_class("dim-label")
            row.add_suffix(ro)
            return row

        # Change button
        edit_btn = Gtk.Button(icon_name="document-edit-symbolic", tooltip_text=t("shortcuts.btn_edit"), valign=Gtk.Align.CENTER)
        edit_btn.add_css_class("flat")
        edit_btn.connect("clicked", lambda _b, e=entry: self._on_edit_entry(e))
        row.add_suffix(edit_btn)

        # Disable / Enable toggle button
        if entry.enabled:
            tog_btn = Gtk.Button(label=t("shortcuts.btn_disable"), valign=Gtk.Align.CENTER)
            tog_btn.add_css_class("pill")
            tog_btn.connect("clicked", lambda _b, e=entry: self._on_disable_entry(e))
            row.add_suffix(tog_btn)
        else:
            can_enable = bool(
                self._config.disabled_shortcut_backups.get(entry.id) or entry.default_accelerators
            )
            if can_enable:
                en_btn = Gtk.Button(label=t("shortcuts.btn_enable"), valign=Gtk.Align.CENTER)
                en_btn.add_css_class("pill")
                en_btn.add_css_class("suggested-action")
                en_btn.connect("clicked", lambda _b, e=entry: self._on_enable_entry(e))
                row.add_suffix(en_btn)

        # Reset / Delete button
        if entry.deletable and entry.custom_path:
            del_btn = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text=t("shortcuts.btn_delete"), valign=Gtk.Align.CENTER)
            del_btn.add_css_class("flat")
            del_btn.connect("clicked", lambda _b, e=entry: self._on_delete_entry(e))
            row.add_suffix(del_btn)
        elif is_pinguin or (entry.default_accelerators and entry.accelerators != entry.default_accelerators):
            rst_btn = Gtk.Button(icon_name="edit-undo-symbolic", tooltip_text=t("shortcuts.btn_reset"), valign=Gtk.Align.CENTER)
            rst_btn.add_css_class("flat")
            rst_btn.connect("clicked", lambda _b, e=entry: self._on_reset_entry(e))
            row.add_suffix(rst_btn)

        return row

    def _on_edit_entry(self, entry: ShortcutEntry) -> None:
        def _applied(new_accel: Optional[str]) -> None:
            new_list = [new_accel] if new_accel else []
            if not new_list:
                disable_shortcut(entry, self._config)
                save_config(self._config)
                self._on_toast(t("shortcuts.disabled_toast", name=entry.name))
            else:
                set_shortcut_accelerators(entry, new_list, self._config)
                save_config(self._config)
                self._on_toast(t("shortcuts.updated_toast", name=entry.name))
            if entry.source == "pinguin-knips" and self._on_pinguin_shortcuts_changed:
                self._on_pinguin_shortcuts_changed()
            self.rescan()

        dlg = ShortcutCaptureDialog(self._window, entry, self._entries, _applied, config=self._config)
        dlg.present(self._window)

    def _on_disable_entry(self, entry: ShortcutEntry) -> None:
        if disable_shortcut(entry, self._config):
            save_config(self._config)
            self._on_toast(t("shortcuts.disabled_toast", name=entry.name))
            if entry.source == "pinguin-knips" and self._on_pinguin_shortcuts_changed:
                self._on_pinguin_shortcuts_changed()
            self.rescan()

    def _on_enable_entry(self, entry: ShortcutEntry) -> None:
        if enable_shortcut(entry, self._config):
            save_config(self._config)
            self._on_toast(t("shortcuts.enabled_toast", name=entry.name))
            if entry.source == "pinguin-knips" and self._on_pinguin_shortcuts_changed:
                self._on_pinguin_shortcuts_changed()
            self.rescan()

    def _on_reset_entry(self, entry: ShortcutEntry) -> None:
        if reset_shortcut(entry, self._config):
            save_config(self._config)
            self._on_toast(t("shortcuts.reset_toast", name=entry.name))
            if entry.source == "pinguin-knips" and self._on_pinguin_shortcuts_changed:
                self._on_pinguin_shortcuts_changed()
            self.rescan()

    def _on_delete_entry(self, entry: ShortcutEntry) -> None:
        if entry.custom_path and delete_custom_gnome_shortcut(entry.custom_path):
            self._on_toast(t("shortcuts.deleted_toast", name=entry.name))
            self.rescan()

    def _on_add_custom(self, _btn: Gtk.Button) -> None:
        def _created(name: str, cmd: str, binding: str) -> None:
            if create_custom_gnome_shortcut(name, cmd, binding):
                self._on_toast(t("shortcuts.updated_toast", name=name))
                self.rescan()

        dlg = NewCustomShortcutDialog(self._window, self._entries, _created)
        dlg.present(self._window)

    def _on_sync_gnome(self, _btn: Gtk.Button) -> None:
        if sync_pinguin_shortcuts_to_gnome(self._config):
            self._on_toast(t("shortcuts.synced_toast"))
            if self._on_pinguin_shortcuts_changed:
                self._on_pinguin_shortcuts_changed()
            self.rescan()

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._search_text = entry.get_text()
        self._populate()

    def _on_filter_changed(self, dd: Gtk.DropDown, _pspec: object) -> None:
        idx = dd.get_selected()
        if 0 <= idx < len(self._filter_cats):
            self._filter_cat = self._filter_cats[idx][0]
            self._populate()
