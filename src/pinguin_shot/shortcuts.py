"""System and application shortcut scanner, conflict detector, and manager."""

from __future__ import annotations

import configparser
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .config import AppConfig

CUSTOM_KEYBINDINGS_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM_KEYBINDING_ENTRY_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
CUSTOM_KEYBINDINGS_PREFIX = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"

GNOME_KEYBINDING_SCHEMAS: Tuple[Tuple[str, str, str], ...] = (
    ("org.gnome.shell.keybindings", "gnome-shell", "screenshot"),
    ("org.gnome.desktop.wm.keybindings", "gnome-wm", "window"),
    ("org.gnome.mutter.keybindings", "gnome-mutter", "system"),
    ("org.gnome.mutter.wayland.keybindings", "gnome-mutter", "system"),
    ("org.gnome.settings-daemon.plugins.media-keys", "gnome-media", "media"),
)

SCREENSHOT_RELATED_KEYS = {
    "screenshot",
    "screenshot-window",
    "show-screenshot-ui",
    "show-screen-recording-ui",
    "area-screenshot",
    "area-screenshot-clip",
    "window-screenshot",
    "window-screenshot-clip",
    "screenshot-clip",
}

MODIFIER_CANONICAL_ORDER = ("<Primary>", "<Super>", "<Alt>", "<Shift>")

MODIFIER_ALIASES = {
    "ctrl": "<Primary>",
    "control": "<Primary>",
    "<ctrl>": "<Primary>",
    "<control>": "<Primary>",
    "<primary>": "<Primary>",
    "win": "<Super>",
    "super": "<Super>",
    "meta": "<Super>",
    "<super>": "<Super>",
    "<mod4>": "<Super>",
    "<meta>": "<Super>",
    "alt": "<Alt>",
    "<alt>": "<Alt>",
    "<mod1>": "<Alt>",
    "shift": "<Shift>",
    "umschalt": "<Shift>",
    "<shift>": "<Shift>",
}

KEY_NAME_ALIASES = {
    "quotedbl": "2",
    "at": "2",
    "section": "3",
    "numbersign": "3",
    "dollar": "4",
    "print": "Print",
    "sys_req": "Print",
    "return": "Return",
    "kp_enter": "Return",
    "space": "space",
    "escape": "Escape",
    "esc": "Escape",
    "tab": "Tab",
    "iso_left_tab": "Tab",
    "backspace": "BackSpace",
    "delete": "Delete",
    "del": "Delete",
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "home": "Home",
    "end": "End",
    "page_up": "Page_Up",
    "prior": "Page_Up",
    "page_down": "Page_Down",
    "next": "Page_Down",
    "xf86audiolowervolume": "XF86AudioLowerVolume",
    "xf86audioraisevolume": "XF86AudioRaiseVolume",
    "xf86audiomute": "XF86AudioMute",
}


@dataclass
class ShortcutEntry:
    """Represents a scanned keyboard shortcut from the desktop or an app."""

    id: str
    source: str
    category: str
    name: str
    description: str = ""
    accelerators: List[str] = field(default_factory=list)
    default_accelerators: List[str] = field(default_factory=list)
    editable: bool = False
    deletable: bool = False
    schema: str = ""
    schema_dir: str = ""
    key: str = ""
    custom_path: str = ""
    command: str = ""
    config_file: str = ""
    pinguin_mode: str = ""  # "fullscreen" | "area" | "window" | ""
    conflicts_with: List[str] = field(default_factory=list)

    @property
    def enabled(self) -> bool:
        return any(a.strip() and a.strip().lower() != "disabled" for a in self.accelerators)


def normalize_accelerator(accel: str) -> str:
    """Normalize an accelerator string into canonical `<Primary><Super><Alt><Shift>key` form."""
    raw = (accel or "").strip()
    if not raw or raw.lower() in ("disabled", "none", "unbound"):
        return ""

    mods = set()
    remainder = raw

    # Extract GTK angle-bracket modifiers like <Shift><Super>2
    bracket_mods = re.findall(r"<[^>]+>", remainder)
    for token in bracket_mods:
        canon = MODIFIER_ALIASES.get(token.lower())
        if canon:
            mods.add(canon)
        remainder = remainder.replace(token, "", 1)

    # Also support KDE/Plus-separated notation e.g. "Meta+Shift+2" or "Ctrl+Alt+T"
    if "+" in remainder and not remainder.startswith("+"):
        parts = [p.strip() for p in remainder.split("+") if p.strip()]
        if len(parts) > 1:
            for part in parts[:-1]:
                canon = MODIFIER_ALIASES.get(part.lower())
                if canon:
                    mods.add(canon)
            remainder = parts[-1]

    key = remainder.strip()
    if not key:
        return ""

    lower_key = key.lower()
    if lower_key in KEY_NAME_ALIASES:
        key = KEY_NAME_ALIASES[lower_key]
    elif len(key) == 1 and key.isalpha():
        key = key.lower()
    elif re.fullmatch(r"f\d{1,2}", lower_key):
        key = lower_key.upper()

    ordered_mods = "".join(m for m in MODIFIER_CANONICAL_ORDER if m in mods)
    return f"{ordered_mods}{key}"


def to_gnome_accelerator(accel: str) -> str:
    """Convert normalized accelerator into GNOME GSettings syntax (`<Control>` instead of `<Primary>`)."""
    norm = normalize_accelerator(accel)
    if not norm:
        return ""
    return norm.replace("<Primary>", "<Control>")


def format_accelerator_display(accel: str, lang: str = "en") -> str:
    """Format an accelerator string into a clean human-readable label."""
    norm = normalize_accelerator(accel)
    if not norm:
        return "Deaktiviert" if lang == "de" else "Disabled"

    labels: List[str] = []
    rest = norm
    mod_map = {
        "<Primary>": "Strg" if lang == "de" else "Ctrl",
        "<Super>": "Win",
        "<Alt>": "Alt",
        "<Shift>": "Umschalt" if lang == "de" else "Shift",
    }
    for mod in MODIFIER_CANONICAL_ORDER:
        if mod in rest:
            labels.append(mod_map[mod])
            rest = rest.replace(mod, "", 1)

    key_disp = rest
    if len(key_disp) == 1 and key_disp.isalpha():
        key_disp = key_disp.upper()
    elif key_disp == "Print":
        key_disp = "Druck" if lang == "de" else "Print"
    elif key_disp == "Escape":
        key_disp = "Esc"
    elif key_disp == "space":
        key_disp = "Leertaste" if lang == "de" else "Space"
    labels.append(key_disp)
    return " + ".join(labels)


def _humanize_key_name(key: str) -> str:
    return key.replace("-", " ").replace("_", " ").strip().capitalize()


def _gsettings_available() -> bool:
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio

        return Gio.SettingsSchemaSource.get_default() is not None
    except Exception:
        return False


def _scan_gnome_gsettings() -> List[ShortcutEntry]:
    entries: List[ShortcutEntry] = []
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio
    except Exception:
        return entries

    schema_src = Gio.SettingsSchemaSource.get_default()
    if schema_src is None:
        return entries

    for schema_id, source, default_cat in GNOME_KEYBINDING_SCHEMAS:
        schema_obj = schema_src.lookup(schema_id, True)
        if schema_obj is None:
            continue
        try:
            settings = Gio.Settings.new(schema_id)
        except Exception:
            continue

        for key_name in sorted(schema_obj.list_keys()):
            if key_name == "custom-keybindings":
                continue
            schema_key = schema_obj.get_key(key_name)
            val_type = schema_key.get_value_type().dup_string()
            if val_type != "as":
                continue
            try:
                current_vals = list(settings.get_strv(key_name))
                default_var = schema_key.get_default_value()
                default_vals = list(default_var.unpack()) if default_var is not None else []
            except Exception:
                continue

            cat = "screenshot" if key_name in SCREENSHOT_RELATED_KEYS else default_cat
            summary = schema_key.get_summary() or _humanize_key_name(key_name)
            desc = schema_key.get_description() or ""
            entries.append(
                ShortcutEntry(
                    id=f"gsettings:{schema_id}:{key_name}",
                    source=source,
                    category=cat,
                    name=summary,
                    description=desc,
                    accelerators=[a for a in current_vals if a],
                    default_accelerators=[a for a in default_vals if a],
                    editable=True,
                    deletable=False,
                    schema=schema_id,
                    key=key_name,
                )
            )

    # Scan GNOME custom keybindings
    media_schema = schema_src.lookup(CUSTOM_KEYBINDINGS_SCHEMA, True)
    entry_schema = schema_src.lookup(CUSTOM_KEYBINDING_ENTRY_SCHEMA, True)
    if media_schema is not None and entry_schema is not None:
        try:
            media_settings = Gio.Settings.new(CUSTOM_KEYBINDINGS_SCHEMA)
            paths = list(media_settings.get_strv("custom-keybindings"))
            for path in paths:
                if not path:
                    continue
                custom = Gio.Settings.new_with_path(CUSTOM_KEYBINDING_ENTRY_SCHEMA, path)
                name = custom.get_string("name") or Path(path.rstrip("/")).name
                command = custom.get_string("command") or ""
                binding = custom.get_string("binding") or ""
                is_pinguin = "pinguin-shot" in command or "pinguin-shot-" in path
                entries.append(
                    ShortcutEntry(
                        id=f"gnome-custom:{path}",
                        source="gnome-custom",
                        category="custom",
                        name=name,
                        description=command,
                        accelerators=[binding] if binding else [],
                        default_accelerators=[],
                        editable=True,
                        deletable=not is_pinguin,
                        schema=CUSTOM_KEYBINDING_ENTRY_SCHEMA,
                        key="binding",
                        custom_path=path,
                        command=command,
                    )
                )
        except Exception:
            pass

    _scan_gnome_extension_schemas(schema_src, entries)
    return entries


_EXT_KEY_HINTS = ("hotkey", "keybinding", "shortcut", "binding", "toggle", "clear", "prev", "next")


def _looks_like_shortcut_key(key_name: str, current_vals: List[str], default_vals: List[str]) -> bool:
    low = key_name.lower()
    if any(h in low for h in _EXT_KEY_HINTS):
        return True
    for val in current_vals + default_vals:
        if "<" in val and ">" in val:
            return True
    return False


def _scan_gnome_extension_schemas(schema_src: object, entries: List[ShortcutEntry]) -> None:
    """Scan GNOME Shell extension GSettings schemas (e.g. Dash to Dock, Clipboard Indicator)."""
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio
    except Exception:
        return

    seen_ids = {e.id for e in entries}
    ext_dirs: List[Path] = []
    for base in (
        Path.home() / ".local" / "share" / "gnome-shell" / "extensions",
        Path("/usr/share/gnome-shell/extensions"),
    ):
        if base.is_dir():
            for child in sorted(base.iterdir()):
                sdir = child / "schemas"
                if (sdir / "gschemas.compiled").is_file():
                    ext_dirs.append(sdir)

    candidates: List[Tuple[str, object, str]] = []
    for sdir in ext_dirs:
        try:
            ext_src = Gio.SettingsSchemaSource.new_from_directory(str(sdir), schema_src, False)
            non_reloc, _reloc = ext_src.list_schemas(False)
            for sid in sorted(non_reloc):
                if sid.startswith("org.gnome.shell.extensions."):
                    sobj = ext_src.lookup(sid, False)
                    if sobj is not None:
                        candidates.append((sid, sobj, str(sdir)))
        except Exception:
            continue

    # Also check system-installed extension schemas in default schema source
    try:
        non_reloc, _reloc = schema_src.list_schemas(True)  # type: ignore[attr-defined]
        for sid in sorted(non_reloc):
            if sid.startswith("org.gnome.shell.extensions."):
                sobj = schema_src.lookup(sid, True)  # type: ignore[attr-defined]
                if sobj is not None:
                    candidates.append((sid, sobj, ""))
    except Exception:
        pass

    for sid, sobj, sdir_str in candidates:
        try:
            settings = (
                Gio.Settings.new_full(sobj, None, None)
                if sdir_str
                else Gio.Settings.new(sid)
            )
        except Exception:
            continue
        ext_short = sid.removeprefix("org.gnome.shell.extensions.")
        for key_name in sorted(sobj.list_keys()):  # type: ignore[attr-defined]
            entry_id = f"gsettings:{sid}:{key_name}"
            if entry_id in seen_ids:
                continue
            schema_key = sobj.get_key(key_name)  # type: ignore[attr-defined]
            if schema_key.get_value_type().dup_string() != "as":
                continue
            try:
                current_vals = list(settings.get_strv(key_name))
                default_var = schema_key.get_default_value()
                default_vals = list(default_var.unpack()) if default_var is not None else []
            except Exception:
                continue
            if not _looks_like_shortcut_key(key_name, current_vals, default_vals):
                continue

            seen_ids.add(entry_id)
            summary = schema_key.get_summary() or _humanize_key_name(key_name)
            desc = schema_key.get_description() or ""
            entries.append(
                ShortcutEntry(
                    id=entry_id,
                    source=f"gnome-ext:{ext_short}",
                    category="system",
                    name=f"{ext_short}: {summary}",
                    description=desc,
                    accelerators=[a for a in current_vals if a],
                    default_accelerators=[a for a in default_vals if a],
                    editable=True,
                    deletable=False,
                    schema=sid,
                    schema_dir=sdir_str,
                    key=key_name,
                )
            )


def _scan_kde_shortcuts(config_home: Path) -> List[ShortcutEntry]:
    kde_file = config_home / "kglobalshortcutsrc"
    if not kde_file.is_file():
        return []
    entries: List[ShortcutEntry] = []
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    try:
        parser.read(kde_file, encoding="utf-8")
    except Exception:
        return entries

    for section in parser.sections():
        if section.startswith("$") or section == "kglobalaccel":
            continue
        for key, raw_val in parser[section].items():
            if key.startswith("_"):
                continue
            parts = raw_val.split(",")
            active_raw = parts[0].strip() if parts else ""
            default_raw = parts[1].strip() if len(parts) > 1 else ""
            desc = parts[2].strip() if len(parts) > 2 else key
            accels = [
                a.strip()
                for a in active_raw.split("\t")
                if a.strip() and a.strip().lower() != "none"
            ]
            defs = [
                a.strip()
                for a in default_raw.split("\t")
                if a.strip() and a.strip().lower() != "none"
            ]
            cat = "screenshot" if "screenshot" in (section + key + desc).lower() else "system"
            entries.append(
                ShortcutEntry(
                    id=f"kde:{section}:{key}",
                    source="kde",
                    category=cat,
                    name=f"{section}: {desc}",
                    description=key,
                    accelerators=accels,
                    default_accelerators=defs,
                    editable=True,
                    config_file=str(kde_file),
                    schema=section,
                    key=key,
                )
            )
    return entries


def _scan_xfce_shortcuts(config_home: Path) -> List[ShortcutEntry]:
    xfce_file = config_home / "xfce4" / "xfconf" / "xfce-perchannel-xml" / "xfce4-keyboard-shortcuts.xml"
    if not xfce_file.is_file():
        return []
    entries: List[ShortcutEntry] = []
    try:
        tree = ET.parse(xfce_file)
        for prop in tree.findall(".//property[@name='custom']/property"):
            shortcut = prop.attrib.get("name", "").strip()
            value = prop.attrib.get("value", "").strip()
            if not shortcut or not value:
                continue
            entries.append(
                ShortcutEntry(
                    id=f"xfce:{shortcut}",
                    source="xfce",
                    category="custom",
                    name=Path(value.split()[0]).name,
                    description=value,
                    accelerators=[shortcut],
                    editable=False,
                    command=value,
                    config_file=str(xfce_file),
                )
            )
    except Exception:
        pass
    return entries


def _scan_wlroots_configs(config_home: Path) -> List[ShortcutEntry]:
    entries: List[ShortcutEntry] = []
    sway_cfg = config_home / "sway" / "config"
    if sway_cfg.is_file():
        try:
            for idx, line in enumerate(sway_cfg.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
                stripped = line.strip()
                if stripped.startswith("bindsym "):
                    rest = stripped[len("bindsym "):].strip()
                    parts = rest.split(None, 1)
                    if len(parts) == 2:
                        combo, cmd = parts
                        entries.append(
                            ShortcutEntry(
                                id=f"sway:{idx}",
                                source="sway",
                                category="system",
                                name=f"Sway: {cmd[:48]}",
                                description=cmd,
                                accelerators=[combo.replace("$mod", "<Super>")],
                                command=cmd,
                                config_file=str(sway_cfg),
                            )
                        )
        except Exception:
            pass

    hypr_cfg = config_home / "hypr" / "hyprland.conf"
    if hypr_cfg.is_file():
        try:
            for idx, line in enumerate(hypr_cfg.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
                stripped = line.strip()
                m = re.match(r"^bind[a-z]*\s*=\s*([^,]+),\s*([^,]+),\s*(.+)$", stripped)
                if m:
                    mods, key, action = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
                    combo = f"{mods}+{key}" if mods else key
                    entries.append(
                        ShortcutEntry(
                            id=f"hyprland:{idx}",
                            source="hyprland",
                            category="system",
                            name=f"Hyprland: {action[:48]}",
                            description=action,
                            accelerators=[combo],
                            command=action,
                            config_file=str(hypr_cfg),
                        )
                    )
        except Exception:
            pass
    return entries


def _scan_app_configs(config_home: Path) -> List[ShortcutEntry]:
    entries: List[ShortcutEntry] = []

    # Flameshot
    flameshot_ini = config_home / "flameshot" / "flameshot.ini"
    if flameshot_ini.is_file():
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            parser.read(flameshot_ini, encoding="utf-8")
            if "Shortcuts" in parser:
                for k, v in parser["Shortcuts"].items():
                    if v.strip():
                        entries.append(
                            ShortcutEntry(
                                id=f"app:flameshot:{k}",
                                source="app",
                                category="app",
                                name=f"Flameshot: {k}",
                                description=str(flameshot_ini),
                                accelerators=[v.strip()],
                                config_file=str(flameshot_ini),
                            )
                        )
        except Exception:
            pass

    # VS Code / VSCodium user keybindings.json
    for app_name, rel in (("VS Code", "Code/User/keybindings.json"), ("VSCodium", "VSCodium/User/keybindings.json")):
        kb_file = config_home / rel
        if kb_file.is_file():
            try:
                raw_text = re.sub(r"//.*", "", kb_file.read_text(encoding="utf-8", errors="ignore"))
                data = json.loads(raw_text)
                if isinstance(data, list):
                    for idx, item in enumerate(data[:120]):
                        if isinstance(item, dict) and item.get("key") and item.get("command"):
                            cmd = str(item["command"])
                            if cmd.startswith("-"):
                                continue
                            entries.append(
                                ShortcutEntry(
                                    id=f"app:{app_name}:{idx}",
                                    source="app",
                                    category="app",
                                    name=f"{app_name}: {cmd}",
                                    description=str(item.get("when", "")),
                                    accelerators=[str(item["key"])],
                                    config_file=str(kb_file),
                                )
                            )
            except Exception:
                pass

    return entries


def _build_pinguin_entries(cfg: AppConfig) -> List[ShortcutEntry]:
    specs = (
        ("fullscreen", "PinguinShot: Vollbild / Fullscreen", cfg.shortcut_fullscreen),
        ("area", "PinguinShot: Freiform-Bereich / Area", cfg.shortcut_area),
        ("window", "PinguinShot: Aktuelles Fenster / Active Window", cfg.shortcut_window),
    )
    return [
        ShortcutEntry(
            id=f"pinguin-shot:{mode}",
            source="pinguin-shot",
            category="pinguin",
            name=title,
            description=f"pinguin-shot --capture {mode}",
            accelerators=[accel] if accel else [],
            editable=True,
            pinguin_mode=mode,
        )
        for mode, title, accel in specs
    ]


def annotate_conflicts(entries: List[ShortcutEntry]) -> List[ShortcutEntry]:
    """Populate `conflicts_with` for all entries sharing a normalized accelerator."""
    by_norm: Dict[str, List[ShortcutEntry]] = {}
    for entry in entries:
        entry.conflicts_with = []
        if not entry.enabled:
            continue
        for accel in entry.accelerators:
            norm = normalize_accelerator(accel)
            if norm:
                by_norm.setdefault(norm, []).append(entry)

    for group in by_norm.values():
        if len(group) < 2:
            continue
        # Ignore self-match between pinguin-shot config entry and its synced gnome-custom entry
        real_ids = {
            e.id
            for e in group
            if not (e.source == "gnome-custom" and "pinguin-shot" in (e.command + e.custom_path))
        }
        if len(real_ids) < 2:
            continue
        for entry in group:
            others = [
                other.name
                for other in group
                if other.id != entry.id
                and not (
                    entry.source == "pinguin-shot"
                    and other.source == "gnome-custom"
                    and "pinguin-shot" in (other.command + other.custom_path)
                )
                and not (
                    other.source == "pinguin-shot"
                    and entry.source == "gnome-custom"
                    and "pinguin-shot" in (entry.command + entry.custom_path)
                )
            ]
            for o in others:
                if o not in entry.conflicts_with:
                    entry.conflicts_with.append(o)
    return entries


def scan_all_shortcuts(
    cfg: Optional[AppConfig] = None,
    config_home: Optional[Path] = None,
    include_gnome: bool = True,
) -> List[ShortcutEntry]:
    """Scan PinguinShot, GNOME GSettings, KDE, XFCE, Sway/Hyprland, and app shortcuts."""
    active_cfg = cfg or AppConfig()
    home_cfg = config_home or Path(active_cfg.save_dir and Path.home() / ".config")
    if config_home is None:
        home_cfg = Path.home() / ".config"

    entries: List[ShortcutEntry] = []
    entries.extend(_build_pinguin_entries(active_cfg))
    if include_gnome and _gsettings_available():
        entries.extend(_scan_gnome_gsettings())
    entries.extend(_scan_kde_shortcuts(home_cfg))
    entries.extend(_scan_xfce_shortcuts(home_cfg))
    entries.extend(_scan_wlroots_configs(home_cfg))
    entries.extend(_scan_app_configs(home_cfg))
    return annotate_conflicts(entries)


def _write_kde_shortcut(entry: ShortcutEntry, new_accels: List[str]) -> bool:
    if not entry.config_file or not entry.schema or not entry.key:
        return False
    kde_file = Path(entry.config_file)
    if not kde_file.is_file():
        return False
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read(kde_file, encoding="utf-8")
    if entry.schema not in parser or entry.key not in parser[entry.schema]:
        return False
    parts = parser[entry.schema][entry.key].split(",")
    while len(parts) < 3:
        parts.append("")
    parts[0] = "\t".join(new_accels) if new_accels else "none"
    parser[entry.schema][entry.key] = ",".join(parts)
    with kde_file.open("w", encoding="utf-8") as handle:
        parser.write(handle, space_around_delimiters=False)
    return True


def _open_gsettings_for_entry(entry: ShortcutEntry):
    import gi

    gi.require_version("Gio", "2.0")
    from gi.repository import Gio

    if entry.schema_dir:
        default_src = Gio.SettingsSchemaSource.get_default()
        ext_src = Gio.SettingsSchemaSource.new_from_directory(entry.schema_dir, default_src, False)
        schema_obj = ext_src.lookup(entry.schema, False)
        if schema_obj is not None:
            return Gio.Settings.new_full(schema_obj, None, None)
    return Gio.Settings.new(entry.schema)


def set_shortcut_accelerators(
    entry: ShortcutEntry,
    new_accels: List[str],
    cfg: AppConfig,
) -> bool:
    """Apply updated accelerators to a shortcut entry (PinguinShot, GNOME, or KDE)."""
    cleaned = [to_gnome_accelerator(a) for a in new_accels if normalize_accelerator(a)]

    if entry.source == "pinguin-shot" and entry.pinguin_mode:
        cfg.set_shortcut(entry.pinguin_mode, cleaned[0] if cleaned else "")
        entry.accelerators = cleaned[:1]
        sync_pinguin_shortcuts_to_gnome(cfg)
        return True

    if entry.source == "gnome-custom" and entry.custom_path:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio

        s = Gio.Settings.new_with_path(CUSTOM_KEYBINDING_ENTRY_SCHEMA, entry.custom_path)
        s.set_string("binding", cleaned[0] if cleaned else "")
        entry.accelerators = cleaned[:1]
        return True

    if entry.schema and entry.key and entry.source.startswith("gnome-"):
        s = _open_gsettings_for_entry(entry)
        s.set_strv(entry.key, cleaned)
        entry.accelerators = cleaned
        return True

    if entry.source == "kde":
        ok = _write_kde_shortcut(entry, cleaned)
        if ok:
            entry.accelerators = cleaned
        return ok

    return False


def disable_shortcut(entry: ShortcutEntry, cfg: AppConfig) -> bool:
    """Disable an active shortcut while backing up its previous bindings for easy restore."""
    if entry.enabled:
        cfg.disabled_shortcut_backups[entry.id] = list(entry.accelerators)
    return set_shortcut_accelerators(entry, [], cfg)


def enable_shortcut(entry: ShortcutEntry, cfg: AppConfig) -> bool:
    """Re-enable a disabled shortcut from backup or default bindings."""
    restore = cfg.disabled_shortcut_backups.get(entry.id) or entry.default_accelerators
    if not restore:
        return False
    ok = set_shortcut_accelerators(entry, restore, cfg)
    if ok:
        cfg.disabled_shortcut_backups.pop(entry.id, None)
    return ok


def reset_shortcut(entry: ShortcutEntry, cfg: AppConfig) -> bool:
    """Reset a GNOME GSettings shortcut back to its schema default."""
    if entry.source == "pinguin-shot" and entry.pinguin_mode:
        from .config import DEFAULT_SHORTCUTS

        default_acc = DEFAULT_SHORTCUTS.get(entry.pinguin_mode, "")
        return set_shortcut_accelerators(entry, [default_acc] if default_acc else [], cfg)

    if entry.schema and entry.key and entry.source.startswith("gnome-") and entry.source != "gnome-custom":
        s = _open_gsettings_for_entry(entry)
        s.reset(entry.key)
        entry.accelerators = [a for a in s.get_strv(entry.key) if a]
        cfg.disabled_shortcut_backups.pop(entry.id, None)
        return True

    if entry.default_accelerators:
        return set_shortcut_accelerators(entry, entry.default_accelerators, cfg)
    return False


def resolve_pinguin_command(mode: str) -> str:
    """Resolve the absolute command line for a global PinguinShot shortcut."""
    local_bin = Path.home() / ".local" / "bin" / "pinguin-shot"
    if local_bin.is_file():
        return f"{local_bin} --capture {mode}"
    found = shutil.which("pinguin-shot")
    if found:
        return f"{found} --capture {mode}"
    src_dir = Path(__file__).resolve().parents[2]
    return f"env PYTHONPATH={src_dir} {sys.executable} -m pinguin_shot --capture {mode}"


def create_custom_gnome_shortcut(name: str, command: str, binding: str, slug: Optional[str] = None) -> str:
    """Create or update a GNOME custom keybinding and return its dconf path."""
    import gi

    gi.require_version("Gio", "2.0")
    from gi.repository import Gio

    schema_src = Gio.SettingsSchemaSource.get_default()
    if schema_src is None or schema_src.lookup(CUSTOM_KEYBINDINGS_SCHEMA, True) is None:
        return ""

    media_settings = Gio.Settings.new(CUSTOM_KEYBINDINGS_SCHEMA)
    existing = list(media_settings.get_strv("custom-keybindings"))

    if slug:
        path = f"{CUSTOM_KEYBINDINGS_PREFIX}{slug}/"
    else:
        idx = 0
        while f"{CUSTOM_KEYBINDINGS_PREFIX}custom{idx}/" in existing:
            idx += 1
        path = f"{CUSTOM_KEYBINDINGS_PREFIX}custom{idx}/"

    if path not in existing:
        existing.append(path)
        media_settings.set_strv("custom-keybindings", existing)

    entry = Gio.Settings.new_with_path(CUSTOM_KEYBINDING_ENTRY_SCHEMA, path)
    entry.set_string("name", name)
    entry.set_string("command", command)
    entry.set_string("binding", to_gnome_accelerator(binding) if binding else "")
    return path


def delete_custom_gnome_shortcut(custom_path: str) -> bool:
    """Remove a GNOME custom keybinding path from media-keys."""
    import gi

    gi.require_version("Gio", "2.0")
    from gi.repository import Gio

    schema_src = Gio.SettingsSchemaSource.get_default()
    if schema_src is None or schema_src.lookup(CUSTOM_KEYBINDINGS_SCHEMA, True) is None:
        return False

    media_settings = Gio.Settings.new(CUSTOM_KEYBINDINGS_SCHEMA)
    existing = list(media_settings.get_strv("custom-keybindings"))
    if custom_path not in existing:
        return False
    entry = Gio.Settings.new_with_path(CUSTOM_KEYBINDING_ENTRY_SCHEMA, custom_path)
    entry.reset("name")
    entry.reset("command")
    entry.reset("binding")
    updated = [p for p in existing if p != custom_path]
    media_settings.set_strv("custom-keybindings", updated)
    return True


def sync_pinguin_shortcuts_to_gnome(cfg: AppConfig) -> bool:
    """Register or update the 3 PinguinShot screenshot hotkeys in GNOME custom keybindings."""
    if not _gsettings_available():
        return False
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio

        schema_src = Gio.SettingsSchemaSource.get_default()
        if schema_src is None or schema_src.lookup(CUSTOM_KEYBINDINGS_SCHEMA, True) is None:
            return False

        # Clean up legacy pinguin-knips custom paths if upgrading
        media_settings = Gio.Settings.new(CUSTOM_KEYBINDINGS_SCHEMA)
        existing_paths = list(media_settings.get_strv("custom-keybindings"))
        for old_path in existing_paths:
            if "pinguin-knips-" in old_path:
                delete_custom_gnome_shortcut(old_path)

        specs = (
            ("pinguin-shot-fullscreen", "PinguinShot: Fullscreen", "fullscreen", cfg.shortcut_fullscreen),
            ("pinguin-shot-area", "PinguinShot: Area", "area", cfg.shortcut_area),
            ("pinguin-shot-window", "PinguinShot: Window", "window", cfg.shortcut_window),
        )
        for slug, label, mode, binding in specs:
            create_custom_gnome_shortcut(
                name=label,
                command=resolve_pinguin_command(mode),
                binding=binding,
                slug=slug,
            )
        return True
    except Exception:
        return False


def get_pinguin_gnome_sync_status(cfg: AppConfig) -> Tuple[bool, bool]:
    """Return `(gnome_supported, all_synced)` for PinguinShot global shortcuts."""
    if not _gsettings_available():
        return (False, False)
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio

        schema_src = Gio.SettingsSchemaSource.get_default()
        if schema_src is None or schema_src.lookup(CUSTOM_KEYBINDINGS_SCHEMA, True) is None:
            return (False, False)

        media_settings = Gio.Settings.new(CUSTOM_KEYBINDINGS_SCHEMA)
        existing = set(media_settings.get_strv("custom-keybindings"))
        expected = (
            ("pinguin-shot-fullscreen", cfg.shortcut_fullscreen),
            ("pinguin-shot-area", cfg.shortcut_area),
            ("pinguin-shot-window", cfg.shortcut_window),
        )
        for slug, accel in expected:
            path = f"{CUSTOM_KEYBINDINGS_PREFIX}{slug}/"
            if path not in existing:
                return (True, False)
            entry = Gio.Settings.new_with_path(CUSTOM_KEYBINDING_ENTRY_SCHEMA, path)
            if normalize_accelerator(entry.get_string("binding")) != normalize_accelerator(accel):
                return (True, False)
        return (True, True)
    except Exception:
        return (False, False)
