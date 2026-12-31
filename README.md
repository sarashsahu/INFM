<p align="center">
  <img src="assets/logo.png" width="72" alt="INFM logo" />
</p>

<h1 align="center">INFM</h1>

<p align="center">
  A tiny, fun Windows app that keeps your PC awake only when you step away — with live escape stats.
  <br />
  <a href="https://github.com/sarashsahu/infmouse-mousemover/releases/latest"><strong>Download INFMSetup.exe (v3.1) →</strong></a>
</p>

<p align="center">
  <img src="assets/screenshot_dial.png" width="230" alt="INFM Dial view" />
  &nbsp;
  <img src="assets/screenshot_stats.png" width="230" alt="INFM Stats view" />
  &nbsp;
  <img src="assets/screenshot_tune.png" width="230" alt="INFM Tune view" />
</p>

## What It Does

- **Watches quietly, steps in automatically** — Activates after your idle timer runs out, and stops the moment you move the mouse or type.
- **Still or Orbit** — Keep your cursor still (zero-move OS ping, default) or let it glide gently in a small circle and return where it started.
- **Live woven `∞` track** — Fills up while watching, orbits a glowing comet while keeping you awake, and shows status right in your taskbar and system tray.
- **Fun escape stats** — Slide over to **STATS** for **Day / Week / Month** totals, streaks, ranks, a hoverable bar chart, and receipt-style conversions (all stored locally).
- **Hands-off** — Pauses on Windows lock and resumes on unlock, supports a global hotkey, starts minimized with Windows, and updates from GitHub Releases.

## Install

Download **`INFMSetup.exe`** from the [latest release](https://github.com/sarashsahu/infmouse-mousemover/releases/latest) and run it (Windows 10 / 11).

Upgrading from **InfMouse**? Your settings and stats copy over automatically on first launch.

## Quick Controls

| Control | What it does |
| --- | --- |
| **Tap the `∞` loop** | Pause / resume (`Auto`) or start / stop (`Manual`) |
| **Still / Orbit** | Zero-move ping vs. gentle circular cursor move (`Auto` only) |
| **Auto / Manual** | Idle-triggered wake vs. manual on/off switch |
| **Global hotkey** | Pause or resume from anywhere (default `Ctrl + Alt + M`) |
| **Close (`×`)** | Tucks INFM into the system tray (**Quit** exits completely) |

Use **`←` / `→`** arrow keys or the bottom rail (**`DIAL` · `STATS` · `TUNE`**) to slide between views.

## Run From Source

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Run tests:

```powershell
python -m unittest -v
```

Build the installer (requires PyInstaller and Inno Setup 6):

```powershell
pip install pyinstaller
python build_exe.py
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" installer.iss
```

This outputs `app setup\INFMSetup.exe`.

## License & Feedback

Released under the [MIT License](LICENSE.txt). No telemetry — settings and stats stay locally under `HKCU\Software\INFM\INFM`.

Changelog: [RELEASE_NOTES.md](RELEASE_NOTES.md) · Feedback: [sarashsahu.me@gmail.com](mailto:sarashsahu.me@gmail.com)
