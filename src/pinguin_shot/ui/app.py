"""Main Libadwaita window and application entrypoint for PinguinShot."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from .. import (  # noqa: E402
    APP_ID,
    APP_NAME,
    AUTHOR_NAME,
    DONATE_URL,
    ISSUES_URL,
    REPO_URL,
    __version__,
)
from ..capture import (  # noqa: E402
    capture_fullscreen_async,
    capture_window_portal_async,
    copy_image_to_clipboard,
    crop_for_monitor,
    get_active_window_size,
    get_window_monitor_index,
    register_portal_app_id,
    save_image_file,
    try_direct_window_capture_sync,
)
from ..config import AppConfig, build_output_path, load_config, save_config  # noqa: E402
from ..i18n import (  # noqa: E402
    available_languages_detailed,
    get_language,
    get_language_flag,
    set_language,
    t,
)
from .area_overlay import AreaSelectionOverlay  # noqa: E402
from .capture_view import CaptureView  # noqa: E402
from .dialogs import BugReportDialog, SetupPermissionsDialog, SupportDialog  # noqa: E402
from .editor_view import EditorView  # noqa: E402
from .settings_view import SettingsView  # noqa: E402
from .shortcuts_view import ShortcutsView  # noqa: E402
from .suite_dialog import PinguinAppsDialog, add_escaped_about_links  # noqa: E402

APP_CSS = """
.hero-card {
    border-radius: 16px;
    padding: 16px 18px;
}
.capture-mode-btn {
    border-radius: 16px;
    transition: all 160ms ease;
}
.capture-mode-btn:hover {
    background-color: alpha(@accent_bg_color, 0.12);
}
.format-pill {
    background-color: alpha(@window_fg_color, 0.08);
    border-radius: 999px;
    padding: 3px 10px;
    font-size: 0.82em;
    font-weight: 600;
}
.compat-pill {
    border-radius: 999px;
    padding: 3px 11px;
    font-size: 0.82em;
    font-weight: 600;
}
.compat-ok {
    background-color: alpha(@success_color, 0.16);
    color: @success_color;
}
.compat-warn {
    background-color: alpha(@warning_color, 0.18);
    color: @warning_color;
}
.icon-rounded {
    border-radius: 8px;
}
.lang-pill {
    font-weight: 600;
    padding-left: 8px;
    padding-right: 8px;
}
.qr-frame {
    background: #ffffff;
    border-radius: 14px;
    padding: 10px;
}
.support-subtle {
    font-size: 0.85em;
    opacity: 0.72;
}
.support-subtle:hover {
    opacity: 1.0;
}
.capture-pad {
    padding: 22px 28px;
    border-radius: 16px;
    min-width: 280px;
}
.color-swatch {
    min-width: 24px;
    min-height: 24px;
    padding: 3px;
    border-radius: 999px;
}
.color-swatch.swatch-active {
    background-color: alpha(@accent_bg_color, 0.28);
    box-shadow: 0 0 0 2px @accent_bg_color;
}
.editor-canvas-bg {
    background-color: alpha(@window_fg_color, 0.04);
}
"""


class PinguinShotWindow(Adw.ApplicationWindow):
    """Main PinguinShot window with Capture, Editor, Shortcuts, and Settings tabs."""

    def __init__(self, app: "PinguinShotApp", config: AppConfig) -> None:
        super().__init__(application=app, title=APP_NAME, default_width=980, default_height=760)
        self.set_icon_name(APP_ID)
        self._config = config
        self._toast_overlay = Adw.ToastOverlay()
        self.set_content(self._toast_overlay)
        self._build_contents()

    def _build_contents(self) -> None:
        toolbar_view = Adw.ToolbarView()

        self._view_stack = Adw.ViewStack()

        self._capture_view = CaptureView(
            self,
            self._config,
            on_capture=self.start_capture,
            on_open_editor=self.open_in_editor,
            on_open_support=self.open_support,
            on_toast=self._show_toast,
            on_open_setup=self.open_setup,
        )
        self._editor_view = EditorView(
            self,
            self._config,
            on_toast=self._show_toast,
            on_saved=lambda _p: self._capture_view.refresh_recent(),
        )
        self._shortcuts_view = ShortcutsView(
            self,
            self._config,
            on_toast=self._show_toast,
            on_pinguin_shortcuts_changed=self._capture_view.refresh_shortcut_labels,
        )
        self._settings_view = SettingsView(
            self,
            self._config,
            on_toast=self._show_toast,
            on_config_changed=self._on_config_changed,
        )

        self._view_stack.add_titled_with_icon(
            self._capture_view,
            "capture",
            t("nav.capture"),
            "camera-photo-symbolic",
        )
        self._view_stack.add_titled_with_icon(
            self._editor_view,
            "editor",
            t("nav.editor"),
            "document-edit-symbolic",
        )
        self._view_stack.add_titled_with_icon(
            self._shortcuts_view,
            "shortcuts",
            t("nav.shortcuts"),
            "preferences-desktop-keyboard-shortcuts-symbolic",
        )
        self._view_stack.add_titled_with_icon(
            self._settings_view,
            "settings",
            t("nav.settings"),
            "emblem-system-symbolic",
        )

        header = Adw.HeaderBar()
        switcher = Adw.ViewSwitcher(stack=self._view_stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(switcher)

        header.pack_end(self._build_main_menu_button())
        header.pack_end(self._build_bug_button())
        header.pack_end(self._build_suite_button())
        header.pack_end(self._build_language_button())

        toolbar_view.add_top_bar(header)
        toolbar_view.set_content(self._view_stack)
        self._toast_overlay.set_child(toolbar_view)

    def _build_language_button(self) -> Gtk.MenuButton:
        current_code = get_language()
        current_flag = get_language_flag(current_code)

        btn = Gtk.MenuButton(tooltip_text=t("menu.language"))
        btn.add_css_class("flat")
        btn.add_css_class("lang-pill")
        btn.set_label(f"{current_flag} {current_code.upper()}")

        popover = Gtk.Popover()
        pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        pop_box.set_margin_top(6)
        pop_box.set_margin_bottom(6)
        pop_box.set_margin_start(6)
        pop_box.set_margin_end(6)

        for code, flag, name in available_languages_detailed():
            row_btn = Gtk.Button()
            row_btn.add_css_class("flat")
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            inner.append(Gtk.Label(label=flag))
            inner.append(Gtk.Label(label=name, xalign=0, hexpand=True))
            if code == current_code:
                inner.append(Gtk.Image.new_from_icon_name("object-select-symbolic"))
            row_btn.set_child(inner)
            row_btn.connect("clicked", lambda _b, c=code, p=popover: self._select_language(c, p))
            pop_box.append(row_btn)

        popover.set_child(pop_box)
        btn.set_popover(popover)
        return btn

    def _select_language(self, code: str, popover: Gtk.Popover) -> None:
        popover.popdown()
        app = self.get_application()
        if app is not None:
            app.activate_action("set-language", GLib.Variant.new_string(code))

    def _build_bug_button(self) -> Gtk.Button:
        btn = Gtk.Button(
            icon_name="mail-send-symbolic",
            tooltip_text=t("menu.report_bug"),
        )
        btn.add_css_class("flat")
        btn.connect("clicked", lambda _b: self.open_bug_report())
        return btn

    def _build_suite_button(self) -> Gtk.Button:
        btn = Gtk.Button(
            icon_name="view-app-grid-symbolic",
            tooltip_text=t("suite.menu"),
        )
        btn.add_css_class("flat")
        btn.connect("clicked", lambda _b: self.open_suite())
        return btn

    def _build_main_menu_button(self) -> Gtk.MenuButton:
        menu = Gio.Menu()
        menu.append(t("menu.open_image"), "app.open-image")
        menu.append(t("menu.setup"), "app.setup")
        menu.append(t("suite.menu"), "app.suite")
        menu.append(t("menu.report_bug"), "app.report-bug")
        support_sec = Gio.Menu()
        support_sec.append(t("menu.support"), "app.support")
        support_sec.append(t("menu.about"), "app.about")
        menu.append_section(None, support_sec)
        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic")
        menu_btn.set_menu_model(menu)
        return menu_btn

    def _on_config_changed(self) -> None:
        self._capture_view.refresh_shortcut_labels()
        self._capture_view.refresh_recent()
        self._shortcuts_view.rescan()

    def open_bug_report(self) -> None:
        dlg = BugReportDialog(self, on_toast=self._show_toast)
        dlg.present(self)

    def open_support(self) -> None:
        dlg = SupportDialog(self)
        dlg.present(self)

    def open_suite(self) -> None:
        dlg = PinguinAppsDialog(self)
        dlg.present(self)

    def open_setup(self) -> None:
        dlg = SetupPermissionsDialog(
            self,
            self._config,
            on_toast=self._show_toast,
            on_changed=self._on_config_changed,
        )
        dlg.present(self)

    def open_in_editor(self, image_path: Path, saved_path: Optional[Path] = None) -> None:
        """Load `image_path` into the annotation editor and focus the Editor tab."""
        self._editor_view.load_image(image_path, saved_path=saved_path or image_path)
        self._view_stack.set_visible_child_name("editor")
        self.set_visible(True)
        self.present()

    def prompt_open_editor_image(self) -> None:
        self._view_stack.set_visible_child_name("editor")
        self._editor_view.prompt_open_image()

    def start_capture(self, mode: str) -> None:
        """Start capture from inside the GUI (optionally hiding window first)."""
        app = self.get_application()
        if not isinstance(app, PinguinShotApp):
            return
        active_monitor_idx = get_window_monitor_index(self)
        delay = max(180 if self._config.hide_main_window else 0, self._config.capture_delay_ms)
        app.hold()
        if self._config.hide_main_window:
            self.set_visible(False)

        def _trigger() -> bool:
            app.run_capture(
                mode,
                from_window=self,
                active_monitor_index=active_monitor_idx,
                release_hold=True,
            )
            return False

        GLib.timeout_add(delay, _trigger)

    def rebuild_ui(self) -> None:
        """Rebuild widgets in place when UI language changes."""
        current_tab = self._view_stack.get_visible_child_name() or "capture"
        img_path = self._editor_view._image_path
        saved_path = self._editor_view._saved_path
        annotations = [a.clone() for a in self._editor_view._annotations]

        self._build_contents()
        if img_path is not None and img_path.is_file():
            self._editor_view.load_image(img_path, saved_path=saved_path)
            self._editor_view._annotations = annotations
            self._editor_view._refresh_action_sensitivity()
        self._view_stack.set_visible_child_name(current_tab)

    def _show_toast(self, text: str) -> None:
        self._toast_overlay.add_toast(Adw.Toast(title=text))


class PinguinShotApp(Adw.Application):
    """Libadwaita application supporting GUI, CLI captures, and file opening."""

    def __init__(self, initial_file: Optional[Path] = None, initial_capture: Optional[str] = None) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_OPEN | Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self._config = load_config()
        if self._config.language:
            set_language(self._config.language)
        self._initial_file = initial_file
        self._initial_capture = initial_capture
        self._window: Optional[PinguinShotWindow] = None
        self._overlay: Optional[AreaSelectionOverlay] = None

    def _ensure_window(self) -> PinguinShotWindow:
        if self._window is None:
            self._window = PinguinShotWindow(self, self._config)
        return self._window

    def do_startup(self) -> None:
        GLib.set_prgname(APP_ID)
        if GLib.get_application_name() != APP_NAME:
            GLib.set_application_name(APP_NAME)
        # Register APP_ID before Adw.Application.do_startup queries xdg-desktop-portal Settings!
        register_portal_app_id()
        Adw.Application.do_startup(self)
        self._load_css_and_icons()

        about_action = Gio.SimpleAction.new("about", None)
        about_action.connect("activate", self._on_about)
        self.add_action(about_action)

        bug_action = Gio.SimpleAction.new("report-bug", None)
        bug_action.connect("activate", lambda _a, _p: self._ensure_window().open_bug_report())
        self.add_action(bug_action)

        support_action = Gio.SimpleAction.new("support", None)
        support_action.connect("activate", lambda _a, _p: self._ensure_window().open_support())
        self.add_action(support_action)

        open_img_action = Gio.SimpleAction.new("open-image", None)
        open_img_action.connect("activate", lambda _a, _p: self._ensure_window().prompt_open_editor_image())
        self.add_action(open_img_action)

        setup_action = Gio.SimpleAction.new("setup", None)
        setup_action.connect("activate", lambda _a, _p: self._ensure_window().open_setup())
        self.add_action(setup_action)

        suite_action = Gio.SimpleAction.new("suite", None)
        suite_action.connect("activate", lambda _a, _p: self._ensure_window().open_suite())
        self.add_action(suite_action)

        lang_action = Gio.SimpleAction.new_stateful(
            "set-language",
            GLib.VariantType.new("s"),
            GLib.Variant.new_string(get_language()),
        )
        lang_action.connect("activate", self._on_set_language)
        self.add_action(lang_action)

    def _load_css_and_icons(self) -> None:
        display = Gdk.Display.get_default()
        if display is None:
            return
        provider = Gtk.CssProvider()
        provider.load_from_data(APP_CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_display(
            display,
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
        repo_icons = Path(__file__).resolve().parents[3] / "data" / "icons"
        if repo_icons.is_dir():
            theme = Gtk.IconTheme.get_for_display(display)
            theme.add_search_path(str(repo_icons))

    def do_activate(self) -> None:
        if self._initial_capture:
            mode = self._initial_capture
            self._initial_capture = None
            self.hold()
            GLib.idle_add(lambda: (self.run_capture(mode, release_hold=True), False)[1])
            return

        win = self._ensure_window()
        if self._initial_file is not None:
            p = self._initial_file
            self._initial_file = None
            win.open_in_editor(p)
        else:
            win.present()

    def do_command_line(self, cmdline: Gio.ApplicationCommandLine) -> int:
        argv = cmdline.get_arguments()[1:]
        capture_mode: Optional[str] = None
        open_file: Optional[Path] = None
        i = 0
        while i < len(argv):
            arg = argv[i]
            if arg == "--capture" and i + 1 < len(argv):
                capture_mode = argv[i + 1]
                i += 2
                continue
            if arg.startswith("--capture="):
                capture_mode = arg.split("=", 1)[1]
                i += 1
                continue
            if arg == "--lang" and i + 1 < len(argv):
                set_language(argv[i + 1])
                i += 2
                continue
            if not arg.startswith("-"):
                cand = Path(arg).expanduser().resolve()
                if cand.is_file():
                    open_file = cand
            i += 1

        if capture_mode in ("fullscreen", "area", "window"):
            self.hold()
            GLib.idle_add(lambda: (self.run_capture(capture_mode, release_hold=True), False)[1])
            return 0

        if open_file is not None:
            self._initial_file = open_file
        self.activate()
        return 0

    def do_open(self, files: list, _n_files: int, _hint: str) -> None:
        target: Optional[Path] = None
        if files and files[0].get_path():
            target = Path(files[0].get_path())
        win = self._ensure_window()
        if target is not None:
            win.open_in_editor(target)
        else:
            win.present()

    def run_capture(
        self,
        mode: str,
        from_window: Optional[PinguinShotWindow] = None,
        active_monitor_index: Optional[int] = None,
        release_hold: bool = False,
    ) -> None:
        """Execute fullscreen, area, or active-window capture asynchronously."""

        def _finish_error(msg: str, cancelled: bool) -> None:
            if from_window is not None:
                from_window.set_visible(True)
                from_window.present()
                from_window._show_toast(
                    t("capture.cancelled_toast") if cancelled else t("capture.failed_toast", error=msg)
                )
            elif not cancelled:
                self._send_notification("PinguinShot", t("capture.failed_toast", error=msg))
            if release_hold:
                self.release()

        if mode == "fullscreen":
            def _on_fs(raw: Path) -> None:
                final_raw = crop_for_monitor(
                    raw,
                    self._config.fullscreen_monitor_mode,
                    active_monitor_index=active_monitor_index,
                )
                if final_raw != raw:
                    raw.unlink(missing_ok=True)
                self._finalize_capture(final_raw, from_window=from_window, release_hold=release_hold)

            capture_fullscreen_async(self._config.include_cursor, None, _on_fs, _finish_error)
            return

        if mode == "window":
            direct = try_direct_window_capture_sync(self._config.include_cursor)
            if direct is not None:
                self._finalize_capture(direct, from_window=from_window, release_hold=release_hold)
                return

            if self._config.window_capture_mode == "portal":
                capture_window_portal_async(
                    lambda p: self._finalize_capture(p, from_window=from_window, release_hold=release_hold),
                    _finish_error,
                )
                return

            # Default on Wayland GNOME: freeze screen silently + 1-click window-sized frame!
            snap_size = get_active_window_size() or (960, 680)

            def _on_win_bg(raw: Path) -> None:
                def _on_selected(cropped: Path) -> None:
                    self._overlay = None
                    raw.unlink(missing_ok=True)
                    self._finalize_capture(cropped, from_window=from_window, release_hold=release_hold)

                def _on_cancelled() -> None:
                    self._overlay = None
                    raw.unlink(missing_ok=True)
                    _finish_error("Cancelled", True)

                self._overlay = AreaSelectionOverlay(
                    self,
                    raw,
                    _on_selected,
                    _on_cancelled,
                    snap_size=snap_size,
                )
                self._overlay.show()

            capture_fullscreen_async(self._config.include_cursor, None, _on_win_bg, _finish_error)
            return

        if mode == "area":
            def _on_area_bg(raw: Path) -> None:
                def _on_selected(cropped: Path) -> None:
                    self._overlay = None
                    raw.unlink(missing_ok=True)
                    self._finalize_capture(cropped, from_window=from_window, release_hold=release_hold)

                def _on_cancelled() -> None:
                    self._overlay = None
                    raw.unlink(missing_ok=True)
                    _finish_error("Cancelled", True)

                self._overlay = AreaSelectionOverlay(self, raw, _on_selected, _on_cancelled)
                self._overlay.show()

            capture_fullscreen_async(self._config.include_cursor, None, _on_area_bg, _finish_error)
            return

        if release_hold:
            self.release()

    def _finalize_capture(
        self,
        captured_path: Path,
        from_window: Optional[PinguinShotWindow],
        release_hold: bool,
    ) -> None:
        saved_path: Optional[Path] = None
        if self._config.auto_save_capture:
            target = build_output_path(self._config)
            saved_path = save_image_file(captured_path, target, file_format=self._config.file_format)

        if self._config.copy_to_clipboard:
            copy_image_to_clipboard(saved_path or captured_path, persist_cli=True)

        if self._config.open_editor_after_capture:
            win = self._ensure_window()
            win.open_in_editor(saved_path or captured_path, saved_path=saved_path)
            win._capture_view.refresh_recent()
            if saved_path is not None:
                msg = (
                    t("capture.saved_copied_toast", name=saved_path.name)
                    if self._config.copy_to_clipboard
                    else t("capture.saved_toast", name=saved_path.name)
                )
                win._show_toast(msg)
        else:
            if from_window is not None:
                from_window.set_visible(True)
                from_window.present()
                from_window._capture_view.refresh_recent()
                if saved_path is not None:
                    msg = (
                        t("capture.saved_copied_toast", name=saved_path.name)
                        if self._config.copy_to_clipboard
                        else t("capture.saved_toast", name=saved_path.name)
                    )
                    from_window._show_toast(msg)
                elif self._config.copy_to_clipboard:
                    from_window._show_toast(t("capture.copied_toast"))
            else:
                if saved_path is not None:
                    self._send_notification("PinguinShot", t("capture.saved_copied_toast", name=saved_path.name))
                elif self._config.copy_to_clipboard:
                    self._send_notification("PinguinShot", t("capture.copied_toast"))

        if release_hold:
            self.release()

    def _send_notification(self, title: str, body: str) -> None:
        try:
            notif = Gio.Notification.new(title)
            notif.set_body(body)
            self.send_notification(None, notif)
        except Exception:
            pass

    def _on_set_language(self, action: Gio.SimpleAction, param: GLib.Variant) -> None:
        code = param.get_string()
        set_language(code)
        self._config.language = get_language()
        save_config(self._config)
        action.set_state(GLib.Variant.new_string(get_language()))
        if self._window is not None:
            self._window.rebuild_ui()

    def _on_about(self, _action: Gio.SimpleAction, _param: object) -> None:
        dlg = Adw.AboutDialog(
            application_name=APP_NAME,
            application_icon=APP_ID,
            version=__version__,
            developer_name=AUTHOR_NAME,
            developers=[AUTHOR_NAME],
            copyright=f"© 2026 {AUTHOR_NAME}",
            license_type=Gtk.License.MIT_X11,
            comments=t("about.comments"),
            website=REPO_URL,
            issue_url=ISSUES_URL,
        )
        dlg.add_link(t("about.donate_link"), DONATE_URL)
        add_escaped_about_links(dlg)
        if self._window is not None:
            dlg.present(self._window)
