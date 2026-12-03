**English** · [Deutsch](README.de.md)

# PinguinShot

**Snap, freeze, annotate, and tame your Linux shortcuts — in one crisp GTK4 app.**

PinguinShot is a modern **GTK4 + Libadwaita** screenshot studio, Cairo annotation editor, and system keyboard shortcut manager built for **Fedora Workstation (GNOME Wayland)** as well as Ubuntu, Debian, and Arch Linux.

Created by **Martin Kurka ([DoctorxCH](https://github.com/DoctorxCH/PinguinShot))** · [☕ Buy Me a Coffee](https://buymeacoffee.com/doctorxch)

---

## Key Features

- **Windows-Style Instant Freeform Capture (`Ctrl + Win + 3`):** freezes the screen immediately as-is and lets you drag a crisp rectangle across any monitor.
- **Multi-Monitor Fullscreen (`Ctrl + Win + 2`):** capture all connected monitors combined, the current monitor (active window), primary monitor, or a specific monitor (configurable in Settings).
- **Active Window Capture (`Ctrl + Win + 4`):** capture the current window directly (or 1-click window frame on GNOME Wayland without Fedora's system picker).
- **Built-in Cairo Annotation Editor:**
  - Freehand **Pen** & **Highlighter** with customizable colors and stroke widths
  - **PDF-style Arrows**, **Rectangles**, **Circles / Ellipses**
  - **Text Labels** and **Text Callouts with Pointer Arrows**
  - Select/Move annotations, Undo/Redo, Zoom Fit / 100%, Save, Save As, and Copy to Clipboard
- **System & App Shortcut Scanner & Manager:**
  - Scans GNOME (`GSettings` + custom keybindings), KDE Plasma, XFCE, Sway, Hyprland, Flameshot, and VS Code shortcuts
  - Detects shortcut conflicts automatically
  - Change, disable (with backup), re-enable, reset to default, or add new custom GNOME shortcuts
- **Smart Output Defaults:** saves directly to your Pictures folder (`~/Bilder` / `~/Pictures`, customizable) and copies to clipboard automatically (`wl-copy` + `Gdk.Clipboard`).

---

## How to Get PinguinShot

### Option A: Download ZIP from GitHub (no `git` required)
1. Open [https://github.com/DoctorxCH/PinguinShot](https://github.com/DoctorxCH/PinguinShot).
2. Click **Code → Download ZIP** and extract it (e.g. `~/Downloads/PinguinShot`).

### Option B: Clone via Terminal
```bash
git clone https://github.com/DoctorxCH/PinguinShot.git
cd PinguinShot
```

### Option C: Flatpak / AppStream
[`packaging/flatpak/io.github.doctorxch.PinguinShot.yml`](packaging/flatpak/io.github.doctorxch.PinguinShot.yml) and [AppStream metainfo](data/io.github.doctorxch.PinguinShot.metainfo.xml) are included.

---

## System Requirements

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

## Installing PinguinShot (no `sudo`)

```bash
cd pinguin-shot
./install.sh
```

This installs PinguinShot into `~/.local/share/pinguin-shot/app`, `~/.local/bin/pinguin-shot`, plus the `.desktop` launcher and scalable SVG penguin icon.

To register the default global shortcuts (`Ctrl + Win + 2`, `Ctrl + Win + 3`, `Ctrl + Win + 4`) in GNOME, click **Sync to GNOME** inside the **Shortcuts** tab (or run `pinguin-shot --sync-shortcuts`).

**Uninstall:**
```bash
./uninstall.sh
```
*(Saved screenshots and `~/.config/pinguin-shot` remain untouched.)*

---

## More Pinguin Apps by DoctorxCH

| App | Description | Repository |
| --- | --- | --- |
| **PinguinInstaller** | Drag & drop installer for archives, AppImages, `.deb`, and `.exe` | [GitHub](https://github.com/DoctorxCH/PinguinInstaller) |
| **PinguinManager** | Task Manager, performance graphs, and logical storage analyzer | [GitHub](https://github.com/DoctorxCH/PinguinManager) |
| **PinguinTerminal** | Beginner-friendly terminal with live explanations and 1-click commands | [GitHub](https://github.com/DoctorxCH/PinguinTerminal) |
| **PinguinPhone** | Android screen mirroring, control, and USB file transfer | [GitHub](https://github.com/DoctorxCH/PinguinPhone) |
| **PinguinShot** | Screenshot studio, annotation editor, and system shortcut manager | [GitHub](https://github.com/DoctorxCH/PinguinShot) |

---

## Support the Project

If PinguinShot makes your Linux workflow smoother, consider buying me a coffee:

<a href="https://buymeacoffee.com/doctorxch"><img src="src/pinguin_shot/assets/buymeacoffee_qr.png" alt="Buy Me a Coffee QR Code" width="130" /></a>

---

## Author & License

- **Author:** Martin Kurka ([DoctorxCH](https://github.com/DoctorxCH/PinguinShot))
- **License:** MIT — see [LICENSE](LICENSE).
