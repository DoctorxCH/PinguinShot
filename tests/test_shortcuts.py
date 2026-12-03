"""Unit tests for shortcut scanning, normalization, and conflict detection."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pinguin_shot.config import AppConfig
from pinguin_shot.shortcuts import (
    ShortcutEntry,
    annotate_conflicts,
    disable_shortcut,
    enable_shortcut,
    format_accelerator_display,
    normalize_accelerator,
    scan_all_shortcuts,
)


class TestShortcuts(unittest.TestCase):
    def test_normalization_and_display(self) -> None:
        self.assertEqual(normalize_accelerator("<Super><Shift>2"), "<Super><Shift>2")
        self.assertEqual(normalize_accelerator("<Ctrl><Super>2"), "<Primary><Super>2")
        self.assertEqual(normalize_accelerator("Meta+Shift+2"), "<Super><Shift>2")
        self.assertEqual(normalize_accelerator("<Shift><Super>quotedbl"), "<Super><Shift>2")
        self.assertEqual(normalize_accelerator("<Control><Alt>t"), "<Primary><Alt>t")
        self.assertEqual(format_accelerator_display("<Shift><Super>3", "en"), "Win + Shift + 3")
        self.assertEqual(format_accelerator_display("<Shift><Super>3", "de"), "Win + Umschalt + 3")

    def test_conflict_detection(self) -> None:
        entries = [
            ShortcutEntry(
                id="pinguin-shot:area",
                source="pinguin-shot",
                category="pinguin",
                name="PinguinShot Area",
                accelerators=["<Shift><Super>3"],
                editable=True,
                pinguin_mode="area",
            ),
            ShortcutEntry(
                id="kde:kwin:slot3",
                source="kde",
                category="system",
                name="KDE Slot 3",
                accelerators=["Meta+Shift+3"],
                editable=True,
            ),
        ]
        annotate_conflicts(entries)
        self.assertIn("KDE Slot 3", entries[0].conflicts_with)
        self.assertIn("PinguinShot Area", entries[1].conflicts_with)

    def test_scan_kde_hypr_sway_vscode_and_disable_enable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_home = Path(tmp)
            kde_file = cfg_home / "kglobalshortcutsrc"
            kde_file.write_text(
                "[spectacle.desktop]\nRectangularRegion=Ctrl+Meta+3,Ctrl+Meta+3,Capture Rectangular Region\n",
                encoding="utf-8",
            )
            sway_dir = cfg_home / "sway"
            sway_dir.mkdir(parents=True)
            (sway_dir / "config").write_text("bindsym $mod+Return exec foot\n", encoding="utf-8")

            vscode_dir = cfg_home / "Code" / "User"
            vscode_dir.mkdir(parents=True)
            (vscode_dir / "keybindings.json").write_text(
                json.dumps([{"key": "ctrl+shift+p", "command": "workbench.action.showCommands"}]),
                encoding="utf-8",
            )

            app_cfg = AppConfig(save_dir=tmp)
            found = scan_all_shortcuts(app_cfg, config_home=cfg_home, include_gnome=False)
            ids = {e.id for e in found}
            self.assertIn("pinguin-shot:area", ids)
            self.assertIn("kde:spectacle.desktop:RectangularRegion", ids)
            self.assertIn("sway:1", ids)
            self.assertIn("app:VS Code:0", ids)

            kde_entry = next(e for e in found if e.id == "kde:spectacle.desktop:RectangularRegion")
            self.assertTrue(kde_entry.conflicts_with)

            # Disable and re-enable KDE shortcut
            self.assertTrue(disable_shortcut(kde_entry, app_cfg))
            self.assertFalse(kde_entry.enabled)
            self.assertTrue(enable_shortcut(kde_entry, app_cfg))
            self.assertTrue(kde_entry.enabled)
            self.assertEqual(kde_entry.accelerators, ["<Control><Super>3"])


if __name__ == "__main__":
    unittest.main()
