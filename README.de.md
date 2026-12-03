[English](README.md) · **Deutsch**

# PinguinShot

**Knipsen, einfrieren, anmerken und System-Tastenkürzel zähmen — in einer modernen GTK4-App.**

PinguinShot ist ein modernes **GTK4 + Libadwaita**-Screenshot-Studio mit integriertem Cairo-Anmerkungs-Editor und System-Tastenkürzel-Manager für **Fedora Workstation (GNOME Wayland)** sowie Ubuntu, Debian und Arch Linux.

Erstellt von **Martin Kurka ([DoctorxCH](https://github.com/DoctorxCH/PinguinShot))** · [☕ Buy Me a Coffee](https://buymeacoffee.com/doctorxch)

---

## Funktionen im Überblick

- **Freiform-Screenshot wie unter Windows (`Strg + Win + 3`):** Friert den Bildschirm sofort exakt so ein, wie er ist — du ziehst direkt mit der Maus ein 4-Eck über den gewünschten Bereich.
- **Vollbild-Screenshot mit Multi-Monitor-Wahl (`Strg + Win + 2`):** In den Einstellungen wählbar zwischen allen Monitoren zusammen, aktuellem Monitor (aktives Fenster), Hauptmonitor oder einem bestimmten Monitor.
- **Aktuelles Fenster (`Strg + Win + 4`):** Nimmt das aktive Fenster direkt auf (unter GNOME Wayland per sofortigem 1-Klick-Fensterrahmen ohne das Fedora-Systemmenü).
- **Integrierter Anmerkungs-Editor:**
  - Freihand-**Stift** & **Textmarker** mit wählbarer Farbe und Strichdicke
  - **Pfeile wie im PDF**, **Rechtecke (4-Ecke)**, **Kreise / Ellipsen**
  - **Text** sowie **Text-Anmerkungen mit Zeiger-Pfeil**
  - Auswählen/Verschieben, Rückgängig/Wiederholen, Speichern als Datei & Kopieren in die Zwischenablage
- **Tastenkürzel-Scanner & -Manager:**
  - Scannt aktuelle Tastenkürzel von GNOME (`GSettings` + eigene Kürzel), KDE Plasma, XFCE, Sway, Hyprland, Flameshot und VS Code
  - Erkennt Doppelbelegungen und Konflikte automatisch
  - Vorhandene Kürzel ändern, vorübergehend deaktivieren (mit Sicherung), wieder aktivieren, zurücksetzen oder neue eigene GNOME-Kürzel anlegen
- **Sinnvolle Standards:** Speicherordner wählbar (Standard: `Bilder`), Kopieren in die Zwischenablage standardmäßig aktiv (`Ja`).

---

## PinguinShot herunterladen

### Option A: ZIP von GitHub laden (ohne `git`)
1. Öffne [https://github.com/DoctorxCH/PinguinShot](https://github.com/DoctorxCH/PinguinShot).
2. Klicke auf **Code → Download ZIP** und entpacke das Archiv (z. B. nach `~/Downloads/PinguinShot`).

### Option B: Per Terminal klonen
```bash
git clone https://github.com/DoctorxCH/PinguinShot.git
cd PinguinShot
```

### Option C: Flatpak / AppStream
[`packaging/flatpak/io.github.doctorxch.PinguinShot.yml`](packaging/flatpak/io.github.doctorxch.PinguinShot.yml) und [AppStream-Metadaten](data/io.github.doctorxch.PinguinShot.metainfo.xml) liegen bereits bei.

---

## Systemvoraussetzungen

- **Fedora:**
  ```bash
  sudo dnf install python3-gobject gtk4 libadwaita python3-cairo python3-pillow libportal-gtk4 wl-clipboard
  ```
- **Ubuntu / Debian / Linux Mint:**
  ```bash
  sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-cairo python3-pil gir1.2-xdp-1.0 gir1.2-xdpgtk4-1.0 wl-clipboard
  ```
- **Arch Linux / Manjaro / EndeavourOS:**
  ```bash
  sudo pacman -S python-gobject gtk4 libadwaita python-cairo python-pillow libportal-gtk4 wl-clipboard
  ```

---

## Installation ohne `sudo`

```bash
cd pinguin-shot
./install.sh
```

Dabei wird PinguinShot sauber im Benutzerverzeichnis installiert (`~/.local/share/pinguin-shot/app`, `~/.local/bin/pinguin-shot`, `.desktop`-Starter und SVG-Pinguin-Icon).

Um die globalen Screenshot-Kürzel (`Strg + Win + 2 / 3 / 4`) direkt in GNOME zu aktivieren, klicke im Tab **Tastenkürzel** auf **In GNOME übernehmen** (oder führe `pinguin-shot --sync-shortcuts` aus).

**Deinstallation:**
```bash
./uninstall.sh
```
*(Deine gespeicherten Screenshots und `~/.config/pinguin-shot` bleiben erhalten.)*

---

## Weitere Pinguin-Apps von DoctorxCH

| App | Beschreibung | Repository |
| --- | --- | --- |
| **PinguinInstaller** | Drag-&-Drop-Installer für Archive, AppImages, `.deb` und `.exe` | [GitHub](https://github.com/DoctorxCH/PinguinInstaller) |
| **PinguinManager** | Task-Manager, Leistungsdiagramme und logische Speicheranalyse | [GitHub](https://github.com/DoctorxCH/PinguinManager) |
| **PinguinTerminal** | Einsteigerfreundliches Terminal mit Live-Erklärungen und 1-Klick-Befehlen | [GitHub](https://github.com/DoctorxCH/PinguinTerminal) |
| **PinguinPhone** | Android-Bildschirmspiegelung, Steuerung und USB-Dateitransfer | [GitHub](https://github.com/DoctorxCH/PinguinPhone) |
| **PinguinShot** | Screenshot-Studio, Anmerkungs-Editor und Tastenkürzel-Manager | [GitHub](https://github.com/DoctorxCH/PinguinShot) |

---

## Projekt unterstützen

Wenn dir PinguinShot im Linux-Alltag Zeit spart, freue ich mich über einen kleinen Kaffee:

<a href="https://buymeacoffee.com/doctorxch"><img src="src/pinguin_shot/assets/buymeacoffee_qr.png" alt="Buy Me a Coffee QR-Code" width="130" /></a>

---

## Autor & Lizenz

- **Autor:** Martin Kurka ([DoctorxCH](https://github.com/DoctorxCH/PinguinShot))
- **Lizenz:** MIT — siehe [LICENSE](LICENSE).
