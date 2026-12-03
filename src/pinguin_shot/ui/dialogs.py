"""Dialogs for shortcut capture, custom shortcut creation, bug reports, and support."""

from __future__ import annotations

import urllib.parse
from pathlib import Path
from typing import Callable, List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from .. import DONATE_URL, ISSUES_URL  # noqa: E402
from ..capture import register_portal_app_id  # noqa: E402
from ..config import AppConfig, save_config  # noqa: E402
from ..i18n import get_language, t  # noqa: E402
from ..permissions import (  # noqa: E402
    check_clipboard_and_storage,
    check_portal_screenshot_permission,
    check_shortcuts_readiness,
)
from ..shortcuts import (  # noqa: E402
    ShortcutEntry,
    disable_shortcut,
    format_accelerator_display,
    normalize_accelerator,
    scan_all_shortcuts,
    sync_pinguin_shortcuts_to_gnome,
)
from ..sysinfo import collect_system_info  # noqa: E402

_MODIFIER_KEYVALS = {
    Gdk.KEY_Shift_L,
    Gdk.KEY_Shift_R,
    Gdk.KEY_Control_L,
    Gdk.KEY_Control_R,
    Gdk.KEY_Alt_L,
    Gdk.KEY_Alt_R,
    Gdk.KEY_Super_L,
    Gdk.KEY_Super_R,
    Gdk.KEY_Meta_L,
    Gdk.KEY_Meta_R,
    Gdk.KEY_Hyper_L,
    Gdk.KEY_Hyper_R,
    Gdk.KEY_ISO_Level3_Shift,
    Gdk.KEY_Caps_Lock,
    Gdk.KEY_Num_Lock,
}


def _open_uri(window: Gtk.Window, uri: str) -> None:
    try:
        launcher = Gtk.UriLauncher(uri=uri)
        launcher.launch(window, None, None)
    except Exception:
        try:
            Gio.AppInfo.launch_default_for_uri(uri, None)
        except Exception:
            pass


def key_event_to_accelerator(
    keyval: int,
    keycode: int,
    state: Gdk.ModifierType,
    display: Optional[Gdk.Display] = None,
) -> Optional[str]:
    """Convert a GTK4 key press event to a canonical `<Shift><Super>2`-style accelerator."""
    if keyval in _MODIFIER_KEYVALS:
        return None

    relevant_mods = state & (
        Gdk.ModifierType.CONTROL_MASK
        | Gdk.ModifierType.SHIFT_MASK
        | Gdk.ModifierType.ALT_MASK
        | Gdk.ModifierType.SUPER_MASK
    )
    if state & Gdk.ModifierType.META_MASK:
        relevant_mods |= Gdk.ModifierType.SUPER_MASK

    # Resolve unshifted base keyval on layout level 0 so Shift+Super+2 gives '2' instead of '"' or '@'
    base_keyval = keyval
    if display is not None and (relevant_mods & Gdk.ModifierType.SHIFT_MASK):
        try:
            ok, mapped_kv, _eff, _lvl, _consumed = display.translate_key(
                keycode, Gdk.ModifierType(0), 0
            )
            if ok and mapped_kv:
                base_keyval = mapped_kv
        except Exception:
            pass

    accel = Gtk.accelerator_name(base_keyval, relevant_mods)
    if not accel:
        return None
    return normalize_accelerator(accel)


class ShortcutCaptureDialog(Adw.Dialog):
    """Interactive keyboard shortcut recorder with live conflict checking."""

    def __init__(
        self,
        parent_window: Adw.ApplicationWindow,
        entry: ShortcutEntry,
        all_entries: List[ShortcutEntry],
        on_applied: Callable[[Optional[str]], None],
        config: Optional[AppConfig] = None,
    ) -> None:
        super().__init__(
            title=t("shortcuts.capture_title"),
            content_width=460,
            content_height=370,
        )
        self._parent = parent_window
        self._entry = entry
        self._all_entries = all_entries
        self._on_applied = on_applied
        self._config = config
        self._conflict_entries: List[ShortcutEntry] = []
        self._captured: Optional[str] = entry.accelerators[0] if entry.accelerators else None

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())

        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=16,
            margin_top=20,
            margin_bottom=20,
            margin_start=24,
            margin_end=24,
        )

        sub = Gtk.Label(
            label=t("shortcuts.capture_subtitle", name=entry.name),
            wrap=True,
            justify=Gtk.Justification.CENTER,
        )
        sub.add_css_class("dim-label")
        box.append(sub)

        # Capture box
        self._key_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=8,
            halign=Gtk.Align.CENTER,
            valign=Gtk.Align.CENTER,
        )
        self._key_box.add_css_class("card")
        self._key_box.add_css_class("capture-pad")
        self._key_label = Gtk.Label()
        self._key_label.add_css_class("title-2")
        self._key_box.append(self._key_label)
        box.append(self._key_box)

        self._conflict_label = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        self._conflict_label.add_css_class("warning")
        self._conflict_label.set_visible(False)
        box.append(self._conflict_label)

        self._resolve_btn = Gtk.Button(
            label=t("shortcuts.capture_disable_conflicts"),
            halign=Gtk.Align.CENTER,
        )
        self._resolve_btn.add_css_class("pill")
        self._resolve_btn.set_visible(False)
        self._resolve_btn.connect("clicked", self._on_disable_conflicts)
        box.append(self._resolve_btn)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, halign=Gtk.Align.CENTER)
        clear_btn = Gtk.Button(label=t("shortcuts.capture_clear"))
        clear_btn.add_css_class("pill")
        clear_btn.add_css_class("destructive-action")
        clear_btn.connect("clicked", self._on_clear)
        btn_row.append(clear_btn)

        cancel_btn = Gtk.Button(label=t("shortcuts.capture_cancel"))
        cancel_btn.add_css_class("pill")
        cancel_btn.connect("clicked", lambda _b: self.close())
        btn_row.append(cancel_btn)

        apply_btn = Gtk.Button(label=t("shortcuts.capture_apply"))
        apply_btn.add_css_class("pill")
        apply_btn.add_css_class("suggested-action")
        apply_btn.connect("clicked", self._on_apply)
        btn_row.append(apply_btn)
        box.append(btn_row)

        toolbar.set_content(box)
        self.set_child(toolbar)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        self._refresh_preview()

    def _refresh_preview(self) -> None:
        lang = get_language()
        self._conflict_entries = []
        if self._captured:
            self._key_label.set_text(format_accelerator_display(self._captured, lang))
            norm = normalize_accelerator(self._captured)
            self._conflict_entries = [
                e
                for e in self._all_entries
                if e.id != self._entry.id
                and e.enabled
                and not (
                    self._entry.source == "pinguin-shot"
                    and e.source == "gnome-custom"
                    and "pinguin-shot-" in e.custom_path
                )
                and any(normalize_accelerator(a) == norm for a in e.accelerators)
            ]
            if self._conflict_entries:
                names = [e.name for e in self._conflict_entries[:3]]
                self._conflict_label.set_text(
                    t("shortcuts.capture_conflict_warn", names=", ".join(names))
                )
                self._conflict_label.set_visible(True)
                has_editable = any(e.editable for e in self._conflict_entries) and self._config is not None
                self._resolve_btn.set_visible(has_editable)
            else:
                self._conflict_label.set_visible(False)
                self._resolve_btn.set_visible(False)
        else:
            self._key_label.set_text(t("shortcuts.capture_waiting"))
            self._conflict_label.set_visible(False)
            self._resolve_btn.set_visible(False)

    def _on_disable_conflicts(self, _btn: Gtk.Button) -> None:
        if self._config is None:
            return
        for c in list(self._conflict_entries):
            if c.editable:
                disable_shortcut(c, self._config)
        save_config(self._config)
        self._refresh_preview()

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if keyval == Gdk.KEY_Escape and not (
            state
            & (
                Gdk.ModifierType.CONTROL_MASK
                | Gdk.ModifierType.ALT_MASK
                | Gdk.ModifierType.SUPER_MASK
            )
        ):
            self.close()
            return True

        accel = key_event_to_accelerator(keyval, keycode, state, Gdk.Display.get_default())
        if accel:
            self._captured = accel
            self._refresh_preview()
        return True

    def _on_clear(self, _btn: Gtk.Button) -> None:
        self._captured = ""
        self._on_applied("")
        self.close()

    def _on_apply(self, _btn: Gtk.Button) -> None:
        self._on_applied(self._captured or "")
        self.close()


class NewCustomShortcutDialog(Adw.Dialog):
    """Create a new custom GNOME global shortcut."""

    def __init__(
        self,
        parent_window: Adw.ApplicationWindow,
        all_entries: List[ShortcutEntry],
        on_created: Callable[[str, str, str], None],
    ) -> None:
        super().__init__(
            title=t("shortcuts.custom_title"),
            content_width=460,
            content_height=380,
        )
        self._parent = parent_window
        self._all_entries = all_entries
        self._on_created = on_created
        self._binding = ""

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())

        clamp = Adw.Clamp(maximum_size=420, margin_top=16, margin_bottom=20, margin_start=18, margin_end=18)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        group = Adw.PreferencesGroup()
        self._entry_name = Adw.EntryRow(title=GLib.markup_escape_text(t("shortcuts.custom_name")))
        self._entry_cmd = Adw.EntryRow(title=GLib.markup_escape_text(t("shortcuts.custom_command")))
        group.add(self._entry_name)
        group.add(self._entry_cmd)

        self._binding_row = Adw.ActionRow(
            title=GLib.markup_escape_text(t("shortcuts.custom_binding")),
            subtitle=t("shortcuts.capture_waiting"),
        )
        pick_btn = Gtk.Button(label=t("shortcuts.btn_edit"), valign=Gtk.Align.CENTER)
        pick_btn.add_css_class("pill")
        pick_btn.connect("clicked", self._on_pick_binding)
        self._binding_row.add_suffix(pick_btn)
        group.add(self._binding_row)
        vbox.append(group)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, halign=Gtk.Align.END)
        cancel_btn = Gtk.Button(label=t("shortcuts.capture_cancel"))
        cancel_btn.add_css_class("pill")
        cancel_btn.connect("clicked", lambda _b: self.close())
        btn_row.append(cancel_btn)

        create_btn = Gtk.Button(label=t("shortcuts.custom_create"))
        create_btn.add_css_class("pill")
        create_btn.add_css_class("suggested-action")
        create_btn.connect("clicked", self._on_create)
        btn_row.append(create_btn)
        vbox.append(btn_row)

        clamp.set_child(vbox)
        toolbar.set_content(clamp)
        self.set_child(toolbar)

    def _on_pick_binding(self, _btn: Gtk.Button) -> None:
        dummy = ShortcutEntry(
            id="new-custom",
            source="gnome-custom",
            category="custom",
            name=self._entry_name.get_text().strip() or t("shortcuts.custom_title"),
            accelerators=[self._binding] if self._binding else [],
            editable=True,
        )

        def _done(val: Optional[str]) -> None:
            self._binding = val or ""
            self._binding_row.set_subtitle(
                format_accelerator_display(self._binding, get_language())
                if self._binding
                else t("shortcuts.capture_waiting")
            )

        dlg = ShortcutCaptureDialog(self._parent, dummy, self._all_entries, _done)
        dlg.present(self._parent)

    def _on_create(self, _btn: Gtk.Button) -> None:
        name = self._entry_name.get_text().strip()
        cmd = self._entry_cmd.get_text().strip()
        if not name or not cmd:
            return
        self._on_created(name, cmd, self._binding)
        self.close()


class BugReportDialog(Adw.Dialog):
    """Contact / Bug Report form opening GitHub Issues or copying to clipboard."""

    def __init__(
        self,
        parent_window: Adw.ApplicationWindow,
        on_toast: Optional[Callable[[str], None]] = None,
    ) -> None:
        super().__init__(title=t("bug.title"), content_width=560, content_height=600)
        self._parent = parent_window
        self._on_toast = on_toast
        self._sysinfo_text = collect_system_info()

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())

        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        clamp = Adw.Clamp(maximum_size=540, margin_top=16, margin_bottom=20, margin_start=18, margin_end=18)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        clamp.set_child(vbox)
        scroll.set_child(clamp)
        toolbar.set_content(scroll)
        self.set_child(toolbar)

        sub_lbl = Gtk.Label(label=t("bug.subtitle"), xalign=0, wrap=True)
        sub_lbl.add_css_class("dim-label")
        vbox.append(sub_lbl)

        form_group = Adw.PreferencesGroup()
        self._categories = [
            t("bug.cat_bug"),
            t("bug.cat_compat"),
            t("bug.cat_feature"),
            t("bug.cat_other"),
        ]
        self._combo_cat = Adw.ComboRow(
            title=GLib.markup_escape_text(t("bug.category")),
            model=Gtk.StringList.new(self._categories),
        )
        form_group.add(self._combo_cat)

        self._entry_subject = Adw.EntryRow(title=GLib.markup_escape_text(t("bug.subject")))
        form_group.add(self._entry_subject)
        vbox.append(form_group)

        desc_lbl = Gtk.Label(label=t("bug.description"), xalign=0, wrap=True)
        desc_lbl.add_css_class("heading")
        vbox.append(desc_lbl)

        self._desc_buffer = Gtk.TextBuffer()
        desc_view = Gtk.TextView(buffer=self._desc_buffer, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        desc_view.set_margin_top(10)
        desc_view.set_margin_bottom(10)
        desc_view.set_margin_start(10)
        desc_view.set_margin_end(10)
        desc_scroll = Gtk.ScrolledWindow(min_content_height=130)
        desc_scroll.add_css_class("card")
        desc_scroll.set_child(desc_view)
        vbox.append(desc_scroll)

        diag_group = Adw.PreferencesGroup()
        self._switch_sysinfo = Adw.SwitchRow(
            title=GLib.markup_escape_text(t("bug.attach_sysinfo")),
            active=True,
        )
        diag_group.add(self._switch_sysinfo)
        vbox.append(diag_group)

        sys_lbl = Gtk.Label(label=self._sysinfo_text, xalign=0, wrap=True, selectable=True)
        sys_lbl.add_css_class("monospace")
        sys_lbl.add_css_class("caption")
        expander = Gtk.Expander(label="System Info")
        expander.set_child(sys_lbl)
        vbox.append(expander)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, halign=Gtk.Align.END)
        btn_row.set_margin_top(6)

        copy_btn = Gtk.Button(label=t("bug.copy"))
        copy_btn.add_css_class("pill")
        copy_btn.connect("clicked", self._on_copy)
        btn_row.append(copy_btn)

        gh_btn = Gtk.Button(label=t("bug.open_github"))
        gh_btn.add_css_class("suggested-action")
        gh_btn.add_css_class("pill")
        gh_btn.connect("clicked", self._on_github)
        btn_row.append(gh_btn)
        vbox.append(btn_row)

    def _compose_report(self) -> tuple[str, str]:
        cat_idx = self._combo_cat.get_selected()
        cat = self._categories[cat_idx] if 0 <= cat_idx < len(self._categories) else "Bug"
        subj = self._entry_subject.get_text().strip()
        start, end = self._desc_buffer.get_bounds()
        desc = self._desc_buffer.get_text(start, end, False).strip()

        title = f"[{cat}] {subj}".strip() if subj else f"[{cat}] PinguinShot Report"
        parts = [f"### Category\n{cat}"]
        if desc:
            parts.append(f"### Description\n{desc}")
        if self._switch_sysinfo.get_active():
            parts.append(f"### System Information\n{self._sysinfo_text}")
        return title, "\n\n".join(parts)

    def _has_content(self) -> bool:
        subj = self._entry_subject.get_text().strip()
        start, end = self._desc_buffer.get_bounds()
        desc = self._desc_buffer.get_text(start, end, False).strip()
        if not subj and not desc:
            dlg = Adw.AlertDialog(heading=t("bug.title"), body=t("bug.empty_error"))
            dlg.add_response("ok", "OK")
            dlg.present(self._parent)
            return False
        return True

    def _on_github(self, _btn: Gtk.Button) -> None:
        if not self._has_content():
            return
        title, body = self._compose_report()
        url = (
            f"{ISSUES_URL}/new?"
            f"title={urllib.parse.quote(title)}&"
            f"body={urllib.parse.quote(body)}"
        )
        _open_uri(self._parent, url)
        self.close()

    def _on_copy(self, _btn: Gtk.Button) -> None:
        title, body = self._compose_report()
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set(f"# {title}\n\n{body}\n")
        if self._on_toast:
            self._on_toast(t("bug.copied_toast"))


class SupportDialog(Adw.Dialog):
    """Tasteful Buy Me a Coffee dialog with QR code and direct browser link."""

    def __init__(self, parent_window: Adw.ApplicationWindow) -> None:
        super().__init__(title=t("support.title"), content_width=380, content_height=450)
        self._parent = parent_window

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())

        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        clamp = Adw.Clamp(maximum_size=340, margin_top=18, margin_bottom=20, margin_start=18, margin_end=18)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, halign=Gtk.Align.CENTER)
        clamp.set_child(vbox)
        scroll.set_child(clamp)
        toolbar.set_content(scroll)
        self.set_child(toolbar)

        body_lbl = Gtk.Label(label=t("support.body"), wrap=True, justify=Gtk.Justification.CENTER)
        body_lbl.add_css_class("dim-label")
        vbox.append(body_lbl)

        qr_path = Path(__file__).resolve().parents[1] / "assets" / "buymeacoffee_qr.png"
        if qr_path.is_file():
            qr_frame = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            qr_frame.add_css_class("qr-frame")
            qr_pic = Gtk.Picture.new_for_filename(str(qr_path))
            qr_pic.set_size_request(180, 180)
            qr_pic.set_can_shrink(True)
            qr_pic.set_content_fit(Gtk.ContentFit.CONTAIN)
            qr_frame.append(qr_pic)
            vbox.append(qr_frame)

        cap_lbl = Gtk.Label(label=t("support.qr_caption"), wrap=True, justify=Gtk.Justification.CENTER)
        cap_lbl.add_css_class("caption")
        cap_lbl.add_css_class("dim-label")
        vbox.append(cap_lbl)

        open_btn = Gtk.Button(label=t("support.open_btn"), halign=Gtk.Align.CENTER)
        open_btn.add_css_class("pill")
        open_btn.add_css_class("suggested-action")
        open_btn.connect("clicked", lambda _b: _open_uri(self._parent, DONATE_URL))
        vbox.append(open_btn)


class SetupPermissionsDialog(Adw.Dialog):
    """Guided readiness & permissions check so Wayland portal + hotkeys are set up upfront."""

    def __init__(
        self,
        parent_window: Adw.ApplicationWindow,
        config: AppConfig,
        on_toast: Optional[Callable[[str], None]] = None,
        on_changed: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(title=t("setup.title"), content_width=560, content_height=460)
        self._parent = parent_window
        self._config = config
        self._on_toast = on_toast
        self._on_changed = on_changed
        self._rows: List[Gtk.Widget] = []

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())

        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        clamp = Adw.Clamp(maximum_size=520, margin_top=16, margin_bottom=20, margin_start=18, margin_end=18)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        sub = Gtk.Label(label=t("setup.subtitle"), xalign=0, wrap=True)
        sub.add_css_class("dim-label")
        vbox.append(sub)

        self._group = Adw.PreferencesGroup()
        vbox.append(self._group)

        recheck_btn = Gtk.Button(label=t("setup.recheck"), halign=Gtk.Align.END)
        recheck_btn.add_css_class("pill")
        recheck_btn.connect("clicked", lambda _b: self._populate())
        vbox.append(recheck_btn)

        clamp.set_child(vbox)
        scroll.set_child(clamp)
        toolbar.set_content(scroll)
        self.set_child(toolbar)
        self._populate()

    def _populate(self) -> None:
        for r in self._rows:
            self._group.remove(r)
        self._rows.clear()

        portal_ok, _p_det = check_portal_screenshot_permission()
        sc_ok, conflict_cnt, _c_names = check_shortcuts_readiness(self._config)
        clip_ok, clip_det = check_clipboard_and_storage(self._config)

        # 1. Portal screenshot permission
        p_row = Adw.ActionRow(
            title=GLib.markup_escape_text(t("setup.portal_title")),
            subtitle=GLib.markup_escape_text(t("setup.portal_desc")),
        )
        p_badge = Gtk.Label(
            label=t("setup.status_ok") if portal_ok else t("setup.status_pending"),
            valign=Gtk.Align.CENTER,
        )
        p_badge.add_css_class("compat-pill")
        p_badge.add_css_class("compat-ok" if portal_ok else "compat-warn")
        p_row.add_suffix(p_badge)
        if not portal_ok:
            btn = Gtk.Button(label=t("setup.portal_btn"), valign=Gtk.Align.CENTER)
            btn.add_css_class("pill")
            btn.add_css_class("suggested-action")
            btn.connect("clicked", self._on_request_portal)
            p_row.add_suffix(btn)
        self._group.add(p_row)
        self._rows.append(p_row)

        # 2. Global shortcuts + conflicts
        sc_sub = t("setup.shortcuts_desc")
        if conflict_cnt:
            sc_sub = f"{sc_sub} ({conflict_cnt})"
        s_row = Adw.ActionRow(
            title=GLib.markup_escape_text(t("setup.shortcuts_title")),
            subtitle=GLib.markup_escape_text(sc_sub),
        )
        s_badge = Gtk.Label(
            label=t("setup.status_ok") if sc_ok else t("setup.status_pending"),
            valign=Gtk.Align.CENTER,
        )
        s_badge.add_css_class("compat-pill")
        s_badge.add_css_class("compat-ok" if sc_ok else "compat-warn")
        s_row.add_suffix(s_badge)
        if not sc_ok:
            btn = Gtk.Button(label=t("setup.shortcuts_btn"), valign=Gtk.Align.CENTER)
            btn.add_css_class("pill")
            btn.add_css_class("suggested-action")
            btn.connect("clicked", self._on_fix_shortcuts)
            s_row.add_suffix(btn)
        self._group.add(s_row)
        self._rows.append(s_row)

        # 3. Storage & clipboard
        c_row = Adw.ActionRow(
            title=GLib.markup_escape_text(t("setup.storage_title")),
            subtitle=GLib.markup_escape_text(f"{t('setup.storage_desc')} ({clip_det})"),
        )
        c_badge = Gtk.Label(
            label=t("setup.status_ok") if clip_ok else t("setup.status_pending"),
            valign=Gtk.Align.CENTER,
        )
        c_badge.add_css_class("compat-pill")
        c_badge.add_css_class("compat-ok" if clip_ok else "compat-warn")
        c_row.add_suffix(c_badge)
        self._group.add(c_row)
        self._rows.append(c_row)

    def _on_request_portal(self, btn: Gtk.Button) -> None:
        btn.set_sensitive(False)
        register_portal_app_id()
        try:
            gi.require_version("Xdp", "1.0")
            from gi.repository import Xdp

            portal = Xdp.Portal()

            def _done(src, res) -> None:
                ok = False
                try:
                    uri = src.take_screenshot_finish(res)
                    ok = bool(uri)
                except GLib.Error:
                    ok = False
                btn.set_sensitive(True)
                self._populate()
                if self._on_changed:
                    self._on_changed()
                if self._on_toast:
                    self._on_toast(t("setup.portal_granted_toast" if ok else "setup.portal_failed_toast"))

            portal.take_screenshot(None, Xdp.ScreenshotFlags(0), None, _done)
        except Exception:
            btn.set_sensitive(True)

    def _on_fix_shortcuts(self, _btn: Gtk.Button) -> None:
        pinguin_norms = {
            normalize_accelerator(self._config.shortcut_fullscreen),
            normalize_accelerator(self._config.shortcut_area),
            normalize_accelerator(self._config.shortcut_window),
        }
        pinguin_norms.discard("")
        for entry in scan_all_shortcuts(self._config):
            if entry.source == "pinguin-shot":
                continue
            if entry.source == "gnome-custom" and "pinguin-shot-" in entry.custom_path:
                continue
            if entry.enabled and entry.editable and any(
                normalize_accelerator(a) in pinguin_norms for a in entry.accelerators
            ):
                disable_shortcut(entry, self._config)
        save_config(self._config)
        sync_pinguin_shortcuts_to_gnome(self._config)
        self._populate()
        if self._on_changed:
            self._on_changed()
        if self._on_toast:
            self._on_toast(t("shortcuts.synced_toast"))
