# Release Notes

## INFM v3.2 (2026-12-31)

### Highlights

- **Renamed GitHub Repository (`app.py`, `installer.iss`, `README.md`, `LICENSE.txt`)**
  - Updated auto-updater API, installer update URL, and docs from `sarashsahu/infmouse-mousemover` to `sarashsahu/INFM`. Existing installs still receive this update via GitHub's repository rename redirect.
- **Full-Color Active Taskbar & Tray Icons (`app.py`)**
  - When **ACTIVE**, the keycap icon fills with the selected Tune color (Mint, Volt, Coral, Amber, Grape), and **Prism** smoothly cycles hues with a matching taskbar overlay badge.
- **Full Prism Theme Styling (`app.py`)**
  - Applied rainbow gradients across window/button borders, nav rail divider & indicator, active tab underline, LED dot, and the boot toggle switch.

### Verification

- Automated test suite: `18/18` tests passing via `py -m unittest -v`.
- Built `dist\INFM.exe` via `py build_exe.py` and compiled `app setup\INFMSetup.exe` with Inno Setup 6.7.3.

---

## INFM v3.1 (2026-12-31)

### Highlights

- **New Unified ∞-Pointer Logo & Tray Icons (`app.py`, `assets/logo.png`, `InfMouse.ico`)**
  - Replaced the stacked icon with a matte squircle keycap where the bone `∞` ribbon ends in a state-colored pointer arrow.
- **Giant Woven ∞ Hero & Compact `296 × 364 px` Shell (`app.py`)**
  - Live figure-8 track traces progress while watching, orbits a smooth comet while awake, and trims ~24×34 px overall.
- **Polished Setup Wizard (`installer.iss`, `LICENSE.txt`)**
  - Added MIT license agreement step, clickable footer feedback link, and exact `#2b2b2b` header logo blend.

### Verification

- Automated test suite: `18/18` tests passing via `py -m unittest -v`.
- Built `dist\INFM.exe` via `py build_exe.py` and compiled `app setup\INFMSetup.exe` with Inno Setup 6.7.3.

---

## INFM v3.0 (2026-12-31)

### Highlights

- **Complete Pocket-Hardware Redesign (`app.py`)**
  - Rebuilt the UI in warm matte obsidian (`#111110` / `#1b1b19`) with bone typography, mono readouts, a live LED dot, and 6 vivid dial palettes (`Prism`, `Acid Mint`, `Volt`, `Coral`, `Amber`, `Grape`).
- **Side-by-Side Sliding Views (`DIAL` | `STATS` | `TUNE`)**
  - Fixed `320 × 398 px` shell with smooth `220 ms` horizontal sliding transitions, a sliding bottom nav rail, and `←`/`→` keyboard navigation — no more window height jumping or duplicate titlebar buttons.
  - Upgraded **DIAL** with a live countdown/escape stopwatch and compact flip-chips; upgraded **STATS** with a huge hero timer, stepped hover-tooltip bars, flat 3-column metrics, and a dotted receipt readout.
- **Renamed to INFM & Clean Upgrade Migration (`app.py`, `win_input.py`, `installer.iss`)**
  - Renamed app, executable (`INFM.exe`), and installer (`INFMSetup.exe`), kept the same Inno Setup `AppId`, and added one-time migration from legacy `InfMouse` `QSettings` and Windows startup entries.

### Verification

- Automated test suite: `18/18` tests passing via `py -m unittest -v` (Python 3.15, PyQt6 6.12.2).
- Built `dist\INFM.exe` via `py build_exe.py` and compiled `app setup\INFMSetup.exe` with Inno Setup 6.7.3.

---

## InfMouse v2.5 (2026-12-31)

### Highlights

- **Playful Escape Stats Area (`motion.py`, `app.py`)**
  - Added an always-visible daily summary strip and collapsible **Day / Week / Month** stats drawer with `ESCAPES`, `COVERED`, `LONGEST`, and `NUDGES` tiles, a theme-colored `7d`/`30d` sparkline, cheeky ranks, streaks, and fun receipt conversions.
  - Persists compact per-day totals (last 90 days) in `QSettings`, counts one save per away session on the first successful ping/glide, clamps sleep/hibernate gaps at `10s`, and ends sessions cleanly on pause or lock.

### Verification

- Local check: `py -m py_compile` passed and `8/8` tests in `MotionAndStateTests` + `WinInputSanityTests` passed (no `PyQt6` in local Python 3.15).
- Full `18`-test suite (including `WindowUiTests`) runs in GitHub Actions CI before release publishing.

---

## InfMouse v2.4 (2026-12-17)

### Highlights

- **Fixed In-App Silent Self-Update Execution (`app.py`)**
  - Fixed a Windows GUI `CreateProcess` flag conflict (`DETACHED_PROCESS | CREATE_NO_WINDOW`) and stripped inherited PyInstaller `_MEI*`/`_PYI*` environment variables inside `launch_silent_update` so downloaded setups reliably install silently and relaunch InfMouse.

### Verification

- Automated test suite: `16` tests passing via `python -m unittest -v`.

---

## InfMouse v2.3 (2026-12-17)

### Highlights

- **Smaller, Faster Executable (`build_exe.py`)**
  - Trimmed unused Qt6 libraries, software OpenGL (`opengl32sw.dll`), PDF/SVG engines, locale `.qm` files, and unused stdlib extensions, shrinking the standalone `.exe` and setup footprint significantly.
- **Improved Update Pop-up & Sculpted Logo (`app.py`, `assets/logo.png`)**
  - Upgraded `UpdateDialog` with a `v<current> → v<latest>` pill, installer size readout, clean formatted **What's new** card (filtering out raw Markdown and older versions), and live download speed (`MB/s`).
  - Refined the circular emblem with a sculpted `-45°`-tilted mouse cursor and subtle dial bezel ring.

### Verification

- Automated test suite: `16` tests passing via `python -m unittest -v`.

---

## InfMouse v2.2 (2026-12-17)

### Highlights

- **In-App Self-Updater & Automatic Relaunch (`app.py`)**
  - Replaced browser-only downloads with a built-in dark `UpdateDialog` (**Update Now**) featuring live MB/percentage progress, SHA-256 + PE header + redirected GitHub host verification, silent installer execution, and automatic relaunch into the new version.
  - Falls back cleanly to opening the GitHub release if a download fails or no setup `.exe` is attached.

### Verification

- Automated test suite: `16` tests passing via `python -m unittest -v`.

---

## InfMouse v2.1 (2026-12-17)

### Highlights

- **Automated GitHub Releases CI (`.github/workflows/release.yml`)**
  - Pushing a new version bump (`APP_VERSION`) to `main` automatically runs `python -m unittest -v`, builds `InfMouse.exe` & `InfMouseSetup.exe`, and publishes the GitHub Release (`v<version>`) with both `.exe` assets attached.
- **Emblem & Update Notification Polish (`app.py`, `assets/logo.png`)**
  - Includes the `45°`-tilted pointer chevron below the woven infinity emblem and delivers direct-from-GitHub update pop-ups to installed `v2.0` users.

### Verification

- Automated test suite: `16` tests passing via `python -m unittest -v`.

---

## InfMouse v2.0 (2026-12-17)

### Highlights

- **Unslopped Dark Hardware UI (`app.py`)**
  - Replaced gradient chrome and uneven button borders with a quiet dark graphite interface (`#0e1015` / `#14171f` / `#171b24`), crisp `1px` hairlines, uniform `28px`/`32px` button heights, a 2-column aligned **Tune** grid, and a custom vector-checkmark `CleanCheckBox`.
  - Updated the circular `MouseHeroButton` instrument dial and circular brand emblem (`assets/logo.png`, `InfMouse.ico` — woven infinity above a `45°`-tilted pointer chevron), 24 radial ticks, countdown ring, ping ripple feedback, and 6 selectable **Dial color** themes (`Prism`, `Emerald`, `Electric`, `Neon Rose`, `Solar`, `Ultraviolet`).

- **Live Windows Taskbar & Tray Status Icons (`app.py`, `win_input.py`)**
  - Added explicit `AppUserModelID` (`sarashsahu.InfMouse.App`), native multi-resolution icons (`16, 20, 24, 32, 48, 64 px`), and `ITaskbarList3::SetOverlayIcon` badges (`TaskbarOverlay`) so status stays visible on both the Windows taskbar button (including pinned shortcuts) and system tray:
    - **Watching:** Sky-blue ring & chevron (`#38bdf8`)
    - **Awake (Active):** Bright emerald circle (`#10b981`) with white active pip badge
    - **Paused / Manual standby / Locked:** Muted slate (`#64748b`)
  - Automatically reapplies taskbar and tray icons on window show and Explorer `TaskbarButtonCreated` / `TaskbarCreated` events.

- **Trigger Modes, Circular Glides & Lock-Screen Handling (`motion.py`, `win_input.py`, `app.py`)**
  - Added **Auto / Manual** trigger modes (`Manual` locks to **Keep Still** and stays active until manually stopped).
  - Updated **Gentle Move** to follow smooth circular paths (`generate_circle_path`) with configurable `8–150 px` radius clamped to the active monitor, returning cleanly to the starting position.
  - Subscribed to `WM_WTSSESSION_CHANGE` (`WTSRegisterSessionNotification`) so InfMouse stops cleanly on Windows lock (`WTS_SESSION_LOCK`) and restores its prior `Auto`/`Manual` state on unlock (`WTS_SESSION_UNLOCK`).

- **GitHub Release Update Pop-up (`app.py`)**
  - Checks `https://api.github.com/repos/sarashsahu/infmouse-mousemover/releases/latest` automatically on startup (`4 s`) and every `12 h` (plus **Tray → Check for Updates**), displaying a dark update dialog with **Download from GitHub** (opens the direct `InfMouseSetup.exe` release asset URL), **Skip version**, and **Later**.

- **Clean Upgrade Installer & Version Metadata (`installer.iss`, `version_info.txt`)**
  - Added Windows PE version metadata (`2.0.0.0`, `sarashsahu`, `Copyright (C) 2026 sarashsahu`).
  - Upgraded `InfMouseSetup.exe` with `WizardStyle=modern dark`, custom dark/rainbow sidebar artwork (`assets/wizard_banner.png`), circular `assets/logo.png`, and automatic process termination + silent uninstall of any previous version before installing v2.0.
  - Added `v2.0 · © 2026 sarashsahu` and a **Feedback ↗** (`mailto:sarashsahu.me@gmail.com`) button inside **Tune**.

### Verification

- Verified clean silent upgrade installation (`InfMouseSetup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART` → exit `0`).
- Automated test suite: `16` tests passing via `python -m unittest -v`.
