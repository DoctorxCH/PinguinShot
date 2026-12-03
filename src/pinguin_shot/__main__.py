"""CLI & GUI entrypoint for PinguinShot."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from . import APP_ID, APP_NAME, __version__
from .config import load_config
from .i18n import set_language
from .shortcuts import scan_all_shortcuts, sync_pinguin_shortcuts_to_gnome


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pinguin-shot",
        description="Screenshot capture, annotation editor, and system shortcut manager for Linux.",
    )
    parser.add_argument(
        "image",
        nargs="?",
        help="Optional PNG/JPG/WebP image to open in the annotation editor.",
    )
    parser.add_argument(
        "--capture",
        choices=("fullscreen", "area", "window"),
        help="Immediately capture fullscreen, freeform area, or active window.",
    )
    parser.add_argument(
        "--lang",
        help="Override UI language code (e.g. 'de' or 'en').",
    )
    parser.add_argument(
        "--scan-shortcuts",
        action="store_true",
        help="Scan system and app shortcuts headlessly and output JSON.",
    )
    parser.add_argument(
        "--sync-shortcuts",
        action="store_true",
        help="Register PinguinShot global shortcuts in GNOME and exit.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_NAME} {__version__}",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args, unknown = parser.parse_known_args(argv)

    if args.lang:
        set_language(args.lang)

    if args.scan_shortcuts:
        cfg = load_config()
        entries = scan_all_shortcuts(cfg)
        payload = [
            {
                "id": e.id,
                "source": e.source,
                "category": e.category,
                "name": e.name,
                "accelerators": e.accelerators,
                "editable": e.editable,
                "conflicts_with": e.conflicts_with,
            }
            for e in entries
        ]
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    if args.sync_shortcuts:
        cfg = load_config()
        ok = sync_pinguin_shortcuts_to_gnome(cfg)
        print("Synced PinguinShot shortcuts to GNOME." if ok else "GNOME GSettings not available.")
        return 0 if ok else 1

    from gi.repository import GLib
    from .capture import register_portal_app_id
    from .ui.app import PinguinShotApp

    GLib.set_prgname(APP_ID)
    GLib.set_application_name(APP_NAME)
    register_portal_app_id()

    initial_file = Path(args.image).expanduser().resolve() if args.image else None
    app = PinguinShotApp(initial_file=initial_file, initial_capture=args.capture)

    # Forward clean flags to Gio.Application so single-instance remote invocation works too
    forwarded = [APP_ID]
    if args.capture:
        forwarded.extend(["--capture", args.capture])
    if args.lang:
        forwarded.extend(["--lang", args.lang])
    if initial_file:
        forwarded.append(str(initial_file))
    forwarded.extend(unknown)
    return app.run(forwarded)


if __name__ == "__main__":
    raise SystemExit(main())
