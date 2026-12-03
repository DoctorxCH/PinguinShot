#!/usr/bin/env bash
set -euo pipefail

APP_ID="io.github.doctorxch.PinguinKnips"
APP_SHARE_DIR="${HOME}/.local/share/pinguin-knips/app"
LOCAL_BIN="${HOME}/.local/bin"
LOCAL_APPS="${HOME}/.local/share/applications"
LOCAL_ICON_DIR="${HOME}/.local/share/icons/hicolor/scalable/apps"

rm -rf "${APP_SHARE_DIR}"
rm -f "${LOCAL_BIN}/pinguin-knips"
rm -f "${LOCAL_APPS}/${APP_ID}.desktop"
rm -f "${LOCAL_ICON_DIR}/${APP_ID}.svg"

if command -v update-desktop-database >/dev/null 2>&1 && [[ -d "${LOCAL_APPS}" ]]; then
    update-desktop-database "${LOCAL_APPS}" >/dev/null 2>&1 || true
fi

printf '[PinguinKnips] PinguinKnips wurde entfernt.\n'
printf '[PinguinKnips] Deine gespeicherten Screenshots und ~/.config/pinguin-knips blieben unangetastet.\n'
