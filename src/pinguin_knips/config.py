"""Persistent JSON configuration for PinguinKnips."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional


DEFAULT_SHORTCUTS: Dict[str, str] = {
    "fullscreen": "<Primary><Super>2",
    "area": "<Primary><Super>3",
    "window": "<Primary><Super>4",
}


def get_config_dir() -> Path:
    """Return user config directory for PinguinKnips."""
    base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / "pinguin-knips"


def get_default_pictures_dir() -> Path:
    """Detect user's XDG Pictures directory (e.g. ~/Bilder or ~/Pictures)."""
    # Check ~/.config/user-dirs.dirs first so CLI/headless tests match desktop
    user_dirs = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")) / "user-dirs.dirs"
    if user_dirs.is_file():
        try:
            for line in user_dirs.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line.startswith("XDG_PICTURES_DIR="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    val = val.replace("$HOME", str(Path.home()))
                    candidate = Path(val).expanduser()
                    if candidate.is_dir():
                        return candidate
        except Exception:
            pass

    for name in ("Bilder", "Pictures"):
        candidate = Path.home() / name
        if candidate.is_dir():
            return candidate
    return Path.home() / "Pictures"


@dataclass
class AppConfig:
    """Application settings persisted in ~/.config/pinguin-knips/settings.json."""

    save_dir: str = field(default_factory=lambda: str(get_default_pictures_dir()))
    copy_to_clipboard: bool = True
    open_editor_after_capture: bool = True
    auto_save_capture: bool = True
    fullscreen_monitor_mode: str = "all"  # "all", "current", "primary", or "monitor:<index>"
    window_capture_mode: str = "overlay"  # "overlay" (frozen click-frame) or "portal" (GNOME interactive)
    include_cursor: bool = False
    capture_delay_ms: int = 150
    hide_main_window: bool = True
    file_format: str = "png"  # "png" or "jpeg"
    filename_pattern: str = "PinguinKnips_%Y-%m-%d_%H-%M-%S"
    shortcut_fullscreen: str = DEFAULT_SHORTCUTS["fullscreen"]
    shortcut_area: str = DEFAULT_SHORTCUTS["area"]
    shortcut_window: str = DEFAULT_SHORTCUTS["window"]
    language: str = ""
    disabled_shortcut_backups: Dict[str, list[str]] = field(default_factory=dict)

    def get_save_path(self) -> Path:
        """Return resolved Path for saving screenshots."""
        p = Path(self.save_dir).expanduser()
        return p if self.save_dir else get_default_pictures_dir()

    def get_shortcut(self, mode: str) -> str:
        """Return configured accelerator for capture mode ('fullscreen'|'area'|'window')."""
        if mode == "fullscreen":
            return self.shortcut_fullscreen
        if mode == "area":
            return self.shortcut_area
        if mode == "window":
            return self.shortcut_window
        return ""

    def set_shortcut(self, mode: str, accel: str) -> None:
        """Set configured accelerator for capture mode."""
        if mode == "fullscreen":
            self.shortcut_fullscreen = accel
        elif mode == "area":
            self.shortcut_area = accel
        elif mode == "window":
            self.shortcut_window = accel


def load_config(config_path: Optional[Path] = None) -> AppConfig:
    """Load configuration from disk, returning defaults if missing or invalid."""
    path = config_path or (get_config_dir() / "settings.json")
    if not path.is_file():
        return AppConfig()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return AppConfig()
    except Exception:
        return AppConfig()

    defaults = AppConfig()
    backups = raw.get("disabled_shortcut_backups", {})
    if not isinstance(backups, dict):
        backups = {}
    clean_backups: Dict[str, list[str]] = {
        str(k): [str(x) for x in v]
        for k, v in backups.items()
        if isinstance(v, list)
    }
    return AppConfig(
        save_dir=str(raw.get("save_dir") or defaults.save_dir),
        copy_to_clipboard=bool(raw.get("copy_to_clipboard", defaults.copy_to_clipboard)),
        open_editor_after_capture=bool(
            raw.get("open_editor_after_capture", defaults.open_editor_after_capture)
        ),
        auto_save_capture=bool(raw.get("auto_save_capture", defaults.auto_save_capture)),
        fullscreen_monitor_mode=str(
            raw.get("fullscreen_monitor_mode") or defaults.fullscreen_monitor_mode
        ),
        window_capture_mode=str(
            raw.get("window_capture_mode") or defaults.window_capture_mode
        )
        if str(raw.get("window_capture_mode") or "overlay") in ("overlay", "portal")
        else "overlay",
        include_cursor=bool(raw.get("include_cursor", defaults.include_cursor)),
        capture_delay_ms=max(0, int(raw.get("capture_delay_ms", defaults.capture_delay_ms))),
        hide_main_window=bool(raw.get("hide_main_window", defaults.hide_main_window)),
        file_format=str(raw.get("file_format") or defaults.file_format).lower()
        if str(raw.get("file_format") or "png").lower() in ("png", "jpeg")
        else "png",
        filename_pattern=str(raw.get("filename_pattern") or defaults.filename_pattern),
        shortcut_fullscreen=str(
            raw.get("shortcut_fullscreen", defaults.shortcut_fullscreen)
        ),
        shortcut_area=str(raw.get("shortcut_area", defaults.shortcut_area)),
        shortcut_window=str(raw.get("shortcut_window", defaults.shortcut_window)),
        language=str(raw.get("language", "")),
        disabled_shortcut_backups=clean_backups,
    )


def save_config(cfg: AppConfig, config_path: Optional[Path] = None) -> Path:
    """Persist configuration atomically to disk."""
    path = config_path or (get_config_dir() / "settings.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(asdict(cfg), indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return path


def build_output_path(cfg: AppConfig, now: Optional[datetime] = None) -> Path:
    """Build a collision-free output file path in `cfg.get_save_path()`."""
    save_dir = cfg.get_save_path()
    save_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime(cfg.filename_pattern or "PinguinKnips_%Y-%m-%d_%H-%M-%S")
    ext = "jpg" if cfg.file_format == "jpeg" else "png"
    candidate = save_dir / f"{stamp}.{ext}"
    counter = 1
    while candidate.exists():
        candidate = save_dir / f"{stamp}_{counter}.{ext}"
        counter += 1
    return candidate
