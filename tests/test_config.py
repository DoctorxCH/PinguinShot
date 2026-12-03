"""Unit tests for persistent AppConfig and output naming."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from pinguin_knips.config import AppConfig, build_output_path, load_config, save_config


class TestConfig(unittest.TestCase):
    def test_defaults_match_user_requirements(self) -> None:
        cfg = AppConfig()
        self.assertTrue(cfg.copy_to_clipboard)
        self.assertTrue(cfg.open_editor_after_capture)
        self.assertEqual(cfg.fullscreen_monitor_mode, "all")
        self.assertEqual(cfg.window_capture_mode, "overlay")
        self.assertEqual(cfg.shortcut_fullscreen, "<Primary><Super>2")
        self.assertEqual(cfg.shortcut_area, "<Primary><Super>3")
        self.assertEqual(cfg.shortcut_window, "<Primary><Super>4")

    def test_save_and_reload_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "settings.json"
            cfg = AppConfig(
                save_dir=tmp,
                copy_to_clipboard=False,
                fullscreen_monitor_mode="primary",
                shortcut_area="<Shift><Super>s",
                disabled_shortcut_backups={"gsettings:org.gnome.shell.keybindings:screenshot": ["<Shift><Super>s"]},
            )
            save_config(cfg, cfg_path)
            loaded = load_config(cfg_path)
            self.assertEqual(loaded.save_dir, tmp)
            self.assertFalse(loaded.copy_to_clipboard)
            self.assertEqual(loaded.fullscreen_monitor_mode, "primary")
            self.assertEqual(loaded.shortcut_area, "<Shift><Super>s")
            self.assertEqual(
                loaded.disabled_shortcut_backups["gsettings:org.gnome.shell.keybindings:screenshot"],
                ["<Shift><Super>s"],
            )

    def test_build_output_path_collision_free(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig(save_dir=tmp)
            dt = datetime(2026, 12, 3, 22, 55, 0)
            p1 = build_output_path(cfg, now=dt)
            p1.write_bytes(b"png1")
            p2 = build_output_path(cfg, now=dt)
            self.assertNotEqual(p1, p2)
            self.assertEqual(p2.name, "PinguinKnips_2026-12-03_22-55-00_1.png")


if __name__ == "__main__":
    unittest.main()
