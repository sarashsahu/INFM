"""INFM: Playful pocket-hardware keep-awake desktop & tray app."""

from __future__ import annotations

from collections import deque
import ctypes.wintypes as wintypes
from dataclasses import dataclass
from datetime import date
import hashlib
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlparse
from urllib.request import Request, urlopen
import winreg

from PyQt6.QtCore import (
    QAbstractNativeEventFilter,
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSettings,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QConicalGradient,
    QDesktopServices,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSystemTrayIcon,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from motion import IdleStateTracker, MoverState, StatsTracker, format_duration, generate_circle_path
from win_input import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    RUN_KEY_PATH,
    TaskbarOverlay,
    WM_HOTKEY,
    WM_WTSSESSION_CHANGE,
    WTS_SESSION_LOCK,
    WTS_SESSION_UNLOCK,
    get_cursor_pos,
    get_idle_info,
    get_monitor_bounds_at,
    get_startup_command,
    is_autostart_enabled,
    move_mouse_to,
    register_hotkey,
    register_session_notification,
    register_window_message,
    send_zero_move,
    set_app_user_model_id,
    set_autostart_enabled,
    set_keep_awake,
    unregister_hotkey,
    unregister_session_notification,
)

APP_VERSION = "3.1"
APP_AUTHOR = "Sarash Sahu"
FEEDBACK_EMAIL = "sarashsahu.me@gmail.com"
GITHUB_REPO = "sarashsahu/infmouse-mousemover"
GITHUB_RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
_ALLOWED_GITHUB_HOSTS = {
    "github.com",
    "www.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}
APP_USER_MODEL_ID = "INFM.App"
HOTKEY_ID = 1
SINGLE_INSTANCE_KEY = "INFMSingleInstance"
LEGACY_STARTUP_VALUE_NAME = "InfMouse"
HOTKEY_PRESETS: list[tuple[str, int, int]] = [
    ("Ctrl + Alt + M", MOD_CONTROL | MOD_ALT, ord("M")),
    ("Ctrl + Shift + M", MOD_CONTROL | MOD_SHIFT, ord("M")),
    ("Ctrl + Alt + P", MOD_CONTROL | MOD_ALT, ord("P")),
    ("Ctrl + Shift + Space", MOD_CONTROL | MOD_SHIFT, 0x20),
]

STATE_COLORS = {
    MoverState.ACTIVE: "#34d399",
    MoverState.WATCHING: "#38bdf8",
    MoverState.PAUSED: "#66645c",
}

DEFAULT_THEME = "mint"

# (label, primary_hex, secondary_hex, active_btn_css, check_hex) — keys kept stable for saved settings.
THEME_PRESETS: dict[str, tuple[str, str, str, str, str]] = {
    "mint": ("Mint", "#34d399", "#6ee7b7", "#34d399", "#34d399"),
    "rainbow": ("Prism", "#4ade80", "#f472b6", "#4ade80", "#4ade80"),
    "sky": ("Volt", "#38bdf8", "#818cf8", "#38bdf8", "#38bdf8"),
    "rose": ("Coral", "#ff6b4a", "#fb7185", "#ff6b4a", "#ff6b4a"),
    "amber": ("Amber", "#fbbf24", "#fb923c", "#fbbf24", "#fbbf24"),
    "violet": ("Grape", "#c084fc", "#f472b6", "#c084fc", "#c084fc"),
}


def _mix_hex(fg_hex: str, bg_hex: str, weight: float) -> str:
    """Blend fg_hex toward bg_hex (weight=1.0 returns fg_hex)."""
    fg, bg = QColor(fg_hex), QColor(bg_hex)
    w = max(0.0, min(1.0, weight))
    return QColor(
        round(bg.red() + (fg.red() - bg.red()) * w),
        round(bg.green() + (fg.green() - bg.green()) * w),
        round(bg.blue() + (fg.blue() - bg.blue()) * w),
    ).name()


def _rainbow_brush(cx: float, cy: float, angle: float = 90.0) -> QBrush:
    grad = QConicalGradient(QPointF(cx, cy), angle)
    for i in range(7):
        grad.setColorAt(i / 6.0, QColor.fromHsl((i * 60) % 360, 235, 168))
    return QBrush(grad)


def _rainbow_qss(x1: int = 0, y1: int = 0, x2: int = 1, y2: int = 1, base_hex: str | None = None, weight: float = 1.0) -> str:
    stops = ("#4ade80", "#38bdf8", "#c084fc", "#f472b6")
    cols = [_mix_hex(c, base_hex, weight) if base_hex else c for c in stops]
    return f"qlineargradient(x1:{x1}, y1:{y1}, x2:{x2}, y2:{y2}, stop:0 {cols[0]}, stop:0.35 {cols[1]}, stop:0.7 {cols[2]}, stop:1 {cols[3]})"


def build_stylesheet(theme_key: str) -> str:
    _, pri, sec, seg_bg, chk = THEME_PRESETS.get(theme_key, THEME_PRESETS[DEFAULT_THEME])
    if theme_key == "rainbow":
        accent_edge = _rainbow_qss(0, 0, 1, 1)
        soft_edge = _rainbow_qss(0, 0, 1, 1, "#111110", 0.50)
        bar_bg = _rainbow_qss(0, 0, 1, 0)
        watch_led_bg = _rainbow_qss(0, 0, 1, 1, "#8c897f", 0.65)
    else:
        accent_edge = pri
        soft_edge = _mix_hex(pri, "#111110", 0.45)
        bar_bg = pri
        watch_led_bg = _mix_hex(pri, "#8c897f", 0.60)
    return APP_STYLESHEET_TEMPLATE.format(
        pri=pri,
        sec=sec,
        seg_bg=seg_bg,
        chk=chk,
        pri_border=soft_edge,
        pri_watch=_mix_hex(pri, "#8c897f", 0.60),
        bar_bg=bar_bg,
        accent_edge=accent_edge,
        watch_led_bg=watch_led_bg,
    )


APP_STYLESHEET_TEMPLATE = """
QWidget#rootWindow {{
    background-color: #111110;
    color: #f4f1ea;
    border: 1px solid {pri_border};
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 13px;
}}
QPushButton {{
    outline: none;
}}
QLabel#statusTag {{
    color: #8c897f;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    font-weight: 700;
}}
QLabel#statusTag[ledState="active"] {{
    color: {pri};
}}
QLabel#statusTag[ledState="watching"] {{
    color: {pri_watch};
}}
QLabel#statusTag[ledState="manual"] {{
    color: {pri};
}}
QLabel#statusTag[ledState="locked"] {{
    color: #ff6b4a;
}}
QLabel#statusLed {{
    background: {watch_led_bg};
    border-radius: 4px;
}}
QLabel#statusLed[ledState="active"] {{
    background: {accent_edge};
}}
QLabel#statusLed[ledState="watching"] {{
    background: {watch_led_bg};
}}
QLabel#statusLed[ledState="manual"] {{
    background-color: transparent;
    border: 2px solid {accent_edge};
}}
QLabel#statusLed[ledState="locked"] {{
    background-color: #ff6b4a;
}}
QLabel#statusLed[ledState="paused"] {{
    background-color: #57534e;
}}
QPushButton#quitLink {{
    background: transparent;
    color: #66645c;
    border: none;
    border-radius: 5px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    font-weight: 700;
    padding: 0 7px;
}}
QPushButton#quitLink:hover {{
    background-color: #2b1815;
    color: #ff8a70;
}}
QLabel#heroTimer {{
    color: #f4f1ea;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 20px;
    font-weight: 700;
}}
QLabel#heroSub {{
    color: #8c897f;
    font-size: 11px;
}}
QPushButton#flipChip {{
    background-color: #1b1b19;
    color: #f4f1ea;
    border: 1px solid {pri_border};
    border-bottom: 2px solid {pri_border};
    border-radius: 9px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 600;
    padding: 0 10px;
}}
QPushButton#flipChip:hover {{
    background-color: #232320;
    border-color: {accent_edge};
}}
QPushButton#flipChip:pressed {{
    background-color: #151513;
    border-bottom-width: 1px;
}}
QPushButton#flipChip[alt="true"] {{
    border-color: {accent_edge};
    color: {pri};
}}
QPushButton#flipChip:disabled {{
    background-color: #151513;
    border-color: #23231f;
    color: #57534e;
}}
QPushButton#ticketBtn {{
    background-color: #171715;
    border: 1px solid {pri_border};
    border-radius: 10px;
}}
QPushButton#ticketBtn:hover {{
    background-color: #20201d;
    border-color: {accent_edge};
}}
QPushButton#ticketBtn:pressed {{
    background-color: #131311;
}}
QLabel#ticketTag {{
    color: #66645c;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    font-weight: 700;
    background: transparent;
}}
QLabel#ticketVal {{
    color: #f4f1ea;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    font-weight: 600;
    background: transparent;
}}
QLabel#ticketArrow {{
    color: {pri};
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 13px;
    font-weight: 700;
    background: transparent;
}}
QPushButton#rangeTab {{
    background: transparent;
    color: #66645c;
    border: none;
    border-bottom: 2px solid transparent;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 700;
    padding: 4px 2px;
}}
QPushButton#rangeTab:hover {{
    color: #c8c4b9;
}}
QPushButton#rangeTab[active="true"] {{
    color: #f4f1ea;
    border-bottom: 2px solid {bar_bg};
}}
QLabel#statsHero {{
    color: #f4f1ea;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 25px;
    font-weight: 700;
}}
QLabel#statsRankLine {{
    color: {pri};
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 700;
}}
QLabel#statsHeadline {{
    color: #d6d2c7;
    font-size: 12px;
}}
QLabel#statsKey {{
    color: #66645c;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 9px;
    font-weight: 700;
}}
QLabel#statsVal {{
    color: #f4f1ea;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 14px;
    font-weight: 700;
}}
QLabel#statsReceipt {{
    color: #8c897f;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    border-top: 1px dashed #32322d;
    padding-top: 5px;
}}
QLabel#sectionTag {{
    color: #66645c;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    font-weight: 700;
}}
QLabel#rowLabel {{
    color: #d6d2c7;
    font-size: 12px;
    font-weight: 500;
}}
QFrame#hairline {{
    background-color: #23231f;
    min-height: 1px;
    max-height: 1px;
}}
QFrame#stepperBox {{
    background-color: transparent;
    border: none;
}}
QSpinBox#stepperInput {{
    background: transparent;
    border: none;
    color: #f4f1ea;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#stepperBtn {{
    background-color: #1b1b19;
    border: 1px solid #2e2e29;
    border-radius: 5px;
    color: #c8c4b9;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    font-weight: 700;
    min-width: 21px;
    max-width: 21px;
    min-height: 21px;
    max-height: 21px;
}}
QPushButton#stepperBtn:hover {{
    background-color: #262622;
    border-color: #46463e;
    color: #f4f1ea;
}}
QSpinBox#stepperInput:disabled, QPushButton#stepperBtn:disabled {{
    color: #4d4a44;
    border-color: #20201c;
    background-color: transparent;
}}
QPushButton#hotkeyChip {{
    background-color: #1b1b19;
    color: #f4f1ea;
    border: 1px solid #2f2f2a;
    border-radius: 6px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    font-weight: 600;
    padding: 0 8px;
}}
QPushButton#hotkeyChip:hover {{
    border-color: {accent_edge};
    background-color: #232320;
}}
QPushButton#swatchBtn {{
    background: transparent;
    border: 2px solid transparent;
    border-radius: 12px;
    padding: 0;
}}
QPushButton#swatchBtn:hover {{
    border-color: #57534e;
}}
QPushButton#swatchBtn[selected="true"] {{
    border-color: #f4f1ea;
}}
QLabel#verLabel {{
    color: #66645c;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
}}
QPushButton#creditLink {{
    background: transparent;
    border: none;
    color: #8c897f;
    font-size: 11px;
    font-weight: 500;
    padding: 2px 0;
}}
QPushButton#creditLink:hover {{
    color: {pri};
}}
QFrame#navRail {{
    background-color: #0b0b0a;
    border-top: 1px solid {pri_border};
}}
QPushButton#navTab {{
    background: transparent;
    color: #66645c;
    border: none;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    font-weight: 700;
}}
QPushButton#navTab:hover {{
    color: #c8c4b9;
}}
QPushButton#navTab[active="true"] {{
    color: #f4f1ea;
}}
QFrame#navIndicator {{
    background: {bar_bg};
    border-radius: 1px;
}}
QMenu {{
    background-color: #161614;
    color: #f4f1ea;
    border: 1px solid #2d2d28;
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 14px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background-color: #252521;
}}
QMenu::item:disabled {{
    color: #66645c;
}}
QMenu::separator {{
    height: 1px;
    background-color: #262622;
    margin: 4px 6px;
}}
QDialog#updateDialog {{
    background-color: #111110;
    color: #f4f1ea;
}}
QLabel#updateTitle {{
    color: #f4f1ea;
    font-size: 15px;
    font-weight: 600;
}}
QLabel#updateMeta {{
    color: #8c897f;
    font-size: 12px;
}}
QLabel#updateVerPill {{
    background-color: #1b1b19;
    color: {pri};
    border: 1px solid #2f2f2a;
    border-radius: 6px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 600;
    padding: 2px 8px;
}}
QFrame#updateNotesCard {{
    background-color: #1b1b19;
    border: 1px solid #2c2c27;
    border-radius: 10px;
}}
QLabel#updateNotesText {{
    color: #d6d2c7;
    font-size: 12px;
}}
QProgressBar#updateProgress {{
    background-color: #1b1b19;
    border: 1px solid #2c2c27;
    border-radius: 4px;
    min-height: 8px;
    max-height: 8px;
}}
QProgressBar#updateProgress::chunk {{
    background: {bar_bg};
    border-radius: 3px;
}}
QPushButton#updateSecondary {{
    background-color: #1b1b19;
    color: #d6d2c7;
    border: 1px solid #2f2f2a;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 500;
    min-height: 30px;
    padding: 0 12px;
}}
QPushButton#updateSecondary:hover {{
    background-color: #252521;
    border-color: #46463e;
    color: #f4f1ea;
}}
QPushButton#updatePrimary {{
    background-color: {pri};
    color: #111110;
    border: none;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 700;
    min-height: 30px;
    padding: 0 14px;
}}
QPushButton#updatePrimary:disabled {{
    color: #66645c;
    background-color: #1b1b19;
}}
"""


@dataclass(frozen=True)
class ReleaseInfo:
    version: str
    download_url: str
    is_direct_exe: bool
    notes: str = ""
    sha256: str = ""
    size: int = 0
    is_setup_exe: bool = False


def parse_version(raw: str) -> tuple[int, ...]:
    """Parse semantic version text (e.g. 'v2.1.0') into a normalized int tuple."""
    match = re.match(r"^\s*v?(\d+(?:\.\d+)*)", raw or "")
    if not match:
        return (0,)
    parts = [int(p) for p in match.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _is_trusted_github_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and (parsed.hostname or "").lower() in _ALLOWED_GITHUB_HOSTS


def _format_release_notes(raw_body: str) -> str:
    """Extract clean bullet lines for the latest release block without raw Markdown noise."""
    lines: list[str] = []
    seen_release_heading = False
    for raw in str(raw_body or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        if s == "---":
            if seen_release_heading:
                break
            continue
        if s.startswith("## "):
            if seen_release_heading:
                break
            seen_release_heading = True
            continue
        if s.startswith("# ") or s.startswith("### "):
            continue
        clean = re.sub(r"`([^`]+)`", r"\1", s)
        clean = re.sub(r"\*\*([^*]+)\*\*", r"\1", clean)
        clean = re.sub(r"\s*\([A-Za-z0-9_./-]+\.(?:py|yml|iss|txt|md|png|ico)[^)]*\)", "", clean)
        if clean.startswith("- "):
            clean = clean[2:].strip()
            if len(clean) > 120:
                clean = clean[:117].rstrip() + "..."
            lines.append(f"• {clean}")
        elif not lines:
            lines.append(clean)
        if len(lines) >= 4:
            break
    result = "\n".join(lines)
    return (result[:320].rstrip() + "...") if len(result) > 320 else result


def fetch_latest_github_release(
    api_url: str = GITHUB_RELEASES_API,
    current_version: str = APP_VERSION,
    timeout: float = 5.0,
) -> ReleaseInfo | None:
    """Return ReleaseInfo if a newer non-prerelease GitHub Release is available."""
    req = Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"INFM/{current_version}",
        },
    )
    with urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name") or "").strip()
    if not tag or parse_version(tag) <= parse_version(current_version):
        return None

    setup_asset: dict | None = None
    exe_asset: dict | None = None
    for asset in data.get("assets") or ():
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").lower()
        url = str(asset.get("browser_download_url") or "")
        if not name.endswith(".exe") or not _is_trusted_github_url(url):
            continue
        if "setup" in name and setup_asset is None:
            setup_asset = asset
        elif exe_asset is None:
            exe_asset = asset

    chosen = setup_asset or exe_asset
    release_page = str(data.get("html_url") or "")
    download_url = (
        str(chosen.get("browser_download_url") or "")
        if chosen is not None
        else (release_page if _is_trusted_github_url(release_page) else "")
    )
    if not download_url:
        return None

    sha256 = ""
    size = 0
    if chosen is not None:
        raw_digest = str(chosen.get("digest") or "").strip().lower()
        if raw_digest.startswith("sha256:"):
            sha256 = raw_digest.split(":", 1)[1].strip()
        try:
            size = max(0, int(chosen.get("size") or 0))
        except (TypeError, ValueError):
            size = 0

    notes = _format_release_notes(str(data.get("body") or ""))
    return ReleaseInfo(
        version=tag.lstrip("vV"),
        download_url=download_url,
        is_direct_exe=chosen is not None,
        notes=notes,
        sha256=sha256,
        size=size,
        is_setup_exe=setup_asset is not None,
    )


def download_release_installer(
    release: ReleaseInfo,
    dest_dir: str | None = None,
    on_progress=None,
    is_cancelled=None,
    timeout: float = 25.0,
) -> str:
    """Download and verify a trusted GitHub release installer .exe to a temp file."""
    if not _is_trusted_github_url(release.download_url):
        raise ValueError("Untrusted download host")

    target_dir = dest_dir or tempfile.gettempdir()
    os.makedirs(target_dir, exist_ok=True)
    safe_ver = re.sub(r"[^0-9A-Za-z._-]", "_", release.version or "latest")
    final_path = os.path.join(target_dir, f"INFMSetup-{safe_ver}.exe")
    part_path = final_path + ".part"

    req = Request(
        release.download_url,
        headers={
            "Accept": "application/octet-stream",
            "User-Agent": f"INFM/{APP_VERSION}",
        },
    )
    hasher = hashlib.sha256()
    downloaded = 0
    header_magic = b""
    try:
        with urlopen(req, timeout=timeout) as resp:
            final_url = resp.geturl() if hasattr(resp, "geturl") else release.download_url
            if final_url and not _is_trusted_github_url(final_url):
                raise ValueError("Redirected to untrusted download host")
            total_hdr = resp.headers.get("Content-Length") if hasattr(resp, "headers") and resp.headers else None
            try:
                total = int(total_hdr) if total_hdr else release.size
            except ValueError:
                total = release.size

            with open(part_path, "wb") as fp:
                while True:
                    if is_cancelled is not None and is_cancelled():
                        raise RuntimeError("Download cancelled")
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    if len(header_magic) < 2:
                        header_magic += chunk[: 2 - len(header_magic)]
                    fp.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    if on_progress is not None:
                        on_progress(downloaded, total)

        if downloaded <= 0 or header_magic != b"MZ":
            raise RuntimeError("Downloaded file is not a valid Windows executable")
        if release.size > 0 and downloaded != release.size:
            raise RuntimeError("Downloaded file size mismatch")
        if release.sha256 and hasher.hexdigest().lower() != release.sha256.lower():
            raise RuntimeError("Checksum verification failed")
        os.replace(part_path, final_path)
        return final_path
    except Exception:
        if os.path.exists(part_path):
            try:
                os.remove(part_path)
            except OSError:
                pass
        raise


def get_installed_relaunch_exe() -> str:
    """Resolve the installed INFM.exe path to relaunch after silent setup."""
    subkey = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{B4A1D7E2-9F3C-4E12-8A45-7C2E9D401A01}_is1"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, subkey, 0, winreg.KEY_READ) as key:
                loc, _ = winreg.QueryValueEx(key, "InstallLocation")
                cand = os.path.join(str(loc).strip().strip('"'), "INFM.exe")
                if cand:
                    return cand
        except OSError:
            pass
    if getattr(sys, "frozen", False):
        return sys.executable
    return os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "INFM", "INFM.exe")


def launch_silent_update(installer_path: str, relaunch_exe: str) -> None:
    """Run downloaded setup silently in a detached helper and relaunch INFM."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_MEI", "_PYI"))}
    env["INFM_SETUP_EXE"] = os.path.abspath(installer_path)
    env["INFM_RELAUNCH_EXE"] = os.path.abspath(relaunch_exe) if relaunch_exe else ""
    script = (
        "Start-Sleep -Milliseconds 500; "
        "$p = Start-Process -FilePath $env:INFM_SETUP_EXE "
        "-ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -Wait -PassThru; "
        "if ($p.ExitCode -eq 0 -and $env:INFM_RELAUNCH_EXE -and (Test-Path $env:INFM_RELAUNCH_EXE)) "
        "{ Start-Process -FilePath $env:INFM_RELAUNCH_EXE }; "
        "Remove-Item -LiteralPath $env:INFM_SETUP_EXE -Force -ErrorAction SilentlyContinue"
    )
    # Never combine DETACHED_PROCESS with CREATE_NO_WINDOW on Windows GUI apps (drops console/script execution).
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-Command", script],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )


def make_swatch_icon(theme_key: str, size: int = 16) -> QIcon:
    """Render a crisp circular color swatch icon for a theme preset."""
    img = QImage(size, size, QImage.Format.Format_RGBA8888)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = size / 2.0
    r = size * 0.44
    if theme_key == "rainbow":
        grad = QConicalGradient(QPointF(c, c), 90.0)
        for i in range(7):
            grad.setColorAt(i / 6.0, QColor.fromHsl((i * 60) % 360, 235, 165))
        p.setBrush(QBrush(grad))
    else:
        _, pri, sec, _, _ = THEME_PRESETS[theme_key]
        grad = QLinearGradient(0, 0, size, size)
        grad.setColorAt(0.0, QColor(pri))
        grad.setColorAt(1.0, QColor(sec))
        p.setBrush(QBrush(grad))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QPointF(c, c), r, r)
    p.end()
    return QIcon(QPixmap.fromImage(img))


def apply_dark_palette(app: QApplication | None) -> None:
    """Keep Fusion base colors aligned with the warm matte obsidian palette."""
    if app is None:
        return
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#111110"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#f4f1ea"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#1b1b19"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#1b1b19"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#f4f1ea"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#f4f1ea"))
    app.setPalette(palette)


STATE_ICON_PALETTES = {
    MoverState.ACTIVE: ("#22221e", "#131311", "#34d399", "#f4f1ea", "#34d399"),
    MoverState.WATCHING: ("#22221e", "#131311", "#38bdf8", "#f4f1ea", "#38bdf8"),
    MoverState.PAUSED: ("#20201d", "#121210", "#3a3a34", "#78756c", "#57534e"),
}

TASKBAR_BADGE_COLORS = {
    MoverState.ACTIVE: ("#10b981", "#ffffff", "INFM active — keeping PC awake"),
    MoverState.WATCHING: ("#38bdf8", "#111110", "INFM watching for idle"),
    MoverState.PAUSED: ("#57534e", "#111110", "INFM paused"),
}


def _lemniscate_point(cx: float, cy: float, rx: float, ry: float, t: float) -> QPointF:
    denom = 1.0 + math.sin(t) ** 2
    return QPointF(
        cx + rx * math.cos(t) / denom * 1.12,
        cy + ry * math.sin(t) * math.cos(t) / denom * 1.95,
    )


def _lemniscate_strand(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    t_start: float,
    t_end: float,
    steps: int = 120,
) -> QPainterPath:
    """Build a smooth parametric figure-8 strand for the infinity emblem."""
    path = QPainterPath()
    for i in range(steps + 1):
        t = t_start + (t_end - t_start) * (i / steps)
        pt = _lemniscate_point(cx, cy, rx, ry, t)
        if i == 0:
            path.moveTo(pt)
        else:
            path.lineTo(pt)
    return path


def render_brand_icon(
    size: int,
    top_hex: str = "#22221e",
    bot_hex: str = "#131311",
    border_hex: str = "#383832",
    ribbon_hex: str = "#f4f1ea",
    arrow_hex: str = "#34d399",
    rainbow: bool = False,
    hue_deg: float | None = None,
) -> QImage:
    """Render INFM's unified ∞-pointer keycap icon (transparent corners)."""
    img = QImage(size, size, QImage.Format.Format_RGBA8888)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    m = size * 0.055
    r = size * 0.24
    fill_rainbow = rainbow and hue_deg is not None
    static_rainbow = rainbow and hue_deg is None
    g = QLinearGradient(0, m, 0, size - m)
    if fill_rainbow:
        h = int(hue_deg) % 360
        g.setColorAt(0.0, QColor.fromHsl(h, 220, 122))
        g.setColorAt(1.0, QColor.fromHsl((h + 55) % 360, 220, 88))
        border_pen = QPen(QColor.fromHsl((h + 25) % 360, 240, 178), max(1.1, size * 0.036))
    else:
        g.setColorAt(0.0, QColor(top_hex))
        g.setColorAt(1.0, QColor(bot_hex))
        border_pen = (
            QPen(_rainbow_brush(size / 2.0, size / 2.0), max(1.1, size * 0.036))
            if static_rainbow
            else QPen(QColor(border_hex), max(1.1, size * 0.032))
        )
    p.setPen(border_pen)
    p.setBrush(g)
    p.drawRoundedRect(QRectF(m, m, size - 2 * m, size - 2 * m), r, r)

    cx, cy = size * 0.50, size * 0.51
    rx, ry = size * 0.295, size * 0.195
    sw = size * 0.076

    strand = _lemniscate_strand(cx, cy, rx, ry, math.pi * 0.06, math.pi * 1.84, steps=160)
    layer = QImage(size, size, QImage.Format.Format_RGBA8888)
    layer.fill(Qt.GlobalColor.transparent)
    lp = QPainter(layer)
    lp.setRenderHint(QPainter.RenderHint.Antialiasing)
    lp.setBrush(Qt.BrushStyle.NoBrush)
    lp.setPen(QPen(QColor(ribbon_hex), sw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    lp.drawPath(strand)
    lp.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
    lp.setPen(QPen(Qt.GlobalColor.transparent, sw * 1.70, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
    lp.drawPath(_lemniscate_strand(cx, cy, rx, ry, math.pi * 0.40, math.pi * 0.60, steps=24))
    lp.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    lp.setPen(QPen(QColor(ribbon_hex), sw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    lp.drawPath(_lemniscate_strand(cx, cy, rx, ry, math.pi * 0.30, math.pi * 0.70, steps=32))
    lp.end()
    p.drawImage(0, 0, layer)

    tip = _lemniscate_point(cx, cy, rx, ry, math.pi * 1.93)
    prev = _lemniscate_point(cx, cy, rx, ry, math.pi * 1.84)
    ang = math.degrees(math.atan2(tip.y() - prev.y(), tip.x() - prev.x())) + 90.0
    p.save()
    p.translate(tip.x(), tip.y())
    p.rotate(ang)
    aw = size * 0.105
    arrow = QPainterPath()
    arrow.moveTo(0.0, -aw * 1.15)
    arrow.lineTo(-aw * 0.85, aw * 0.65)
    arrow.lineTo(0.0, aw * 0.28)
    arrow.lineTo(aw * 0.85, aw * 0.65)
    arrow.closeSubpath()
    arrow_brush = QLinearGradient(-aw, -aw, aw, aw) if static_rainbow else QBrush(QColor(arrow_hex))
    if static_rainbow:
        arrow_brush.setColorAt(0.0, QColor("#4ade80"))
        arrow_brush.setColorAt(0.5, QColor("#38bdf8"))
        arrow_brush.setColorAt(1.0, QColor("#f472b6"))
    p.setPen(QPen(QColor("#38bdf8") if static_rainbow else QColor(arrow_hex), max(0.8, size * 0.014), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(arrow_brush)
    p.drawPath(arrow)
    p.restore()
    p.end()
    return img


def make_tray_icon(state: MoverState, theme_key: str = DEFAULT_THEME, hue_deg: float | None = None) -> QIcon:
    """Render INFM's unified ∞-pointer icon (full theme fill when ACTIVE, dark keycap otherwise)."""
    icon_hue: float | None = None
    if state == MoverState.PAUSED:
        top_hex, bot_hex, border_hex, ribbon_hex, arrow_hex = STATE_ICON_PALETTES[MoverState.PAUSED]
        use_rainbow = False
    else:
        _, pri, sec, _, _ = THEME_PRESETS.get(theme_key, THEME_PRESETS[DEFAULT_THEME])
        use_rainbow = theme_key == "rainbow"
        ribbon_hex = "#f4f1ea"
        if state == MoverState.ACTIVE:
            top_hex = _mix_hex(pri, "#090908", 0.86)
            bot_hex = _mix_hex(pri, "#090908", 0.56)
            border_hex = _mix_hex(pri, "#ffffff", 0.58)
            arrow_hex = "#ffffff"
            if use_rainbow:
                icon_hue = 0.0 if hue_deg is None else hue_deg
        else:
            top_hex, bot_hex = "#22221e", "#131311"
            border_hex, arrow_hex = _mix_hex(pri, "#2a2a25", 0.50), _mix_hex(sec, pri, 0.50)
    icon = QIcon()
    for size in (16, 20, 24, 32, 48, 64):
        icon.addPixmap(
            QPixmap.fromImage(
                render_brand_icon(size, top_hex, bot_hex, border_hex, ribbon_hex, arrow_hex, rainbow=use_rainbow, hue_deg=icon_hue)
            )
        )
    return icon


def make_taskbar_overlay_image(
    state: MoverState,
    size: int = 16,
    theme_key: str = DEFAULT_THEME,
    hue_deg: float | None = None,
) -> QImage:
    """Render a crisp 16x16 taskbar badge tinted to the selected Tune color."""
    _, pri, _, _, _ = THEME_PRESETS.get(theme_key, THEME_PRESETS[DEFAULT_THEME])
    img = QImage(size, size, QImage.Format.Format_RGBA8888)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = size / 2.0
    r = size * 0.44
    use_rainbow = theme_key == "rainbow" and state != MoverState.PAUSED
    if state == MoverState.PAUSED:
        p.setPen(QPen(QColor("#111110"), max(1.5, size * 0.12)))
        p.setBrush(QColor("#57534e"))
        p.drawEllipse(QPointF(c, c), r, r)
    elif state == MoverState.ACTIVE:
        p.setPen(QPen(QColor("#111110"), max(1.5, size * 0.12)))
        if use_rainbow and hue_deg is not None:
            fill = QBrush(QColor.fromHsl(int(hue_deg) % 360, 225, 148))
        else:
            fill = _rainbow_brush(c, c) if use_rainbow else QColor(pri)
        p.setBrush(fill)
        p.drawEllipse(QPointF(c, c), r, r)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#f4f1ea"))
        p.drawEllipse(QPointF(c, c), r * 0.34, r * 0.34)
    else:
        # Hollow theme ring distinguishes WATCHING from solid ACTIVE even in the same hue.
        p.setPen(QPen(QColor("#111110"), max(1.5, size * 0.12)))
        p.setBrush(QColor("#111110"))
        p.drawEllipse(QPointF(c, c), r, r)
        p.setPen(QPen(_rainbow_brush(c, c) if use_rainbow else QColor(pri), max(1.8, size * 0.18)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(c, c), r * 0.72, r * 0.72)
    p.end()
    return img


class GlobalHotkeyFilter(QAbstractNativeEventFilter):
    """Forwards Win32 WM_HOTKEY, session lock, and taskbar recreation events."""

    def __init__(
        self,
        on_hotkey,
        on_session_change=None,
        on_taskbar_created=None,
        hwnd: int | None = None,
    ) -> None:
        super().__init__()
        self._on_hotkey = on_hotkey
        self._on_session_change = on_session_change
        self._on_taskbar_created = on_taskbar_created
        self._hwnd = hwnd
        self._taskbar_btn_msg = register_window_message("TaskbarButtonCreated")
        self._taskbar_tray_msg = register_window_message("TaskbarCreated")

    def nativeEventFilter(self, eventType, message):  # noqa: N802 (Qt override)
        if eventType == b"windows_generic_MSG" and message is not None:
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self._on_hotkey()
                return True, 0
            if (
                msg.message == WM_WTSSESSION_CHANGE
                and self._on_session_change is not None
                and (self._hwnd is None or (msg.hWnd or 0) == self._hwnd)
            ):
                if msg.wParam == WTS_SESSION_LOCK:
                    self._on_session_change(True)
                elif msg.wParam == WTS_SESSION_UNLOCK:
                    self._on_session_change(False)
            elif (
                self._on_taskbar_created is not None
                and msg.message in (self._taskbar_btn_msg, self._taskbar_tray_msg)
                and msg.message != 0
                and (self._hwnd is None or (msg.hWnd or 0) in (0, self._hwnd))
            ):
                self._on_taskbar_created()
        return False, 0


class StepperSpin(QFrame):
    """Compact inline stepper wrapping a buttonless QSpinBox."""

    def __init__(self, minimum: int, maximum: int, value: int, suffix: str) -> None:
        super().__init__()
        self.setObjectName("stepperBox")
        self.setFixedSize(106, 24)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 0, 2, 0)
        layout.setSpacing(0)

        self._minus = QPushButton("−")
        self._minus.setObjectName("stepperBtn")
        self._minus.setCursor(Qt.CursorShape.PointingHandCursor)
        self._minus.setAutoRepeat(True)
        self._minus.setAutoDefault(False)
        self._minus.setDefault(False)
        self._minus.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._spin = QSpinBox()
        self._spin.setObjectName("stepperInput")
        self._spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self._spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._spin.setRange(minimum, maximum)
        self._spin.setValue(value)
        self._spin.setSuffix(suffix)
        self._spin.setKeyboardTracking(False)
        self.valueChanged = self._spin.valueChanged

        self._plus = QPushButton("+")
        self._plus.setObjectName("stepperBtn")
        self._plus.setCursor(Qt.CursorShape.PointingHandCursor)
        self._plus.setAutoRepeat(True)
        self._plus.setAutoDefault(False)
        self._plus.setDefault(False)
        self._plus.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._minus.clicked.connect(self._spin.stepDown)
        self._plus.clicked.connect(self._spin.stepUp)

        layout.addWidget(self._minus)
        layout.addWidget(self._spin, 1)
        layout.addWidget(self._plus)

    def value(self) -> int:
        return self._spin.value()

    def setValue(self, val: int) -> None:  # noqa: N802 (Qt naming parity)
        self._spin.setValue(val)


class MouseHeroButton(QPushButton):
    """Giant woven infinity track: progress meter, orbiting comet, cursor cue, and pause toggle."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(240, 124)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFlat(True)

        self._state = MoverState.WATCHING
        self._idle_ratio = 0.0
        self._still_mode = True
        self._theme = DEFAULT_THEME
        self._locked = False
        self._accent_hex = STATE_COLORS[MoverState.WATCHING]
        self._phase = 0.0
        self._bounce = 0.0
        self._hovered = False
        self._trail: deque[tuple[float, float]] = deque(maxlen=20)

        self._bounce_timer = QTimer(self)
        self._bounce_timer.setInterval(25)
        self._bounce_timer.timeout.connect(self._tick_bounce)

        self._fx_timer = QTimer(self)
        self._fx_timer.setInterval(40)
        self._fx_timer.timeout.connect(self._tick_fx)

    def _sync_fx_timer(self) -> None:
        want = (
            self.isVisible()
            and not self._locked
            and self._state != MoverState.PAUSED
            and (self._state == MoverState.ACTIVE or self._theme == "rainbow")
        )
        if want and not self._fx_timer.isActive():
            self._fx_timer.start()
        elif not want and self._fx_timer.isActive():
            self._fx_timer.stop()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().showEvent(event)
        self._sync_fx_timer()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().hideEvent(event)
        self._sync_fx_timer()

    def _tick_fx(self) -> None:
        self._phase = (self._phase + 3.0) % 360.0
        self.update()

    def set_status(
        self,
        state: MoverState,
        idle_ratio: float,
        still_mode: bool,
        accent_hex: str | None = None,
        theme: str | None = None,
        locked: bool = False,
    ) -> None:
        clamped_ratio = max(0.0, min(1.0, idle_ratio))
        resolved_accent = accent_hex or STATE_COLORS[state]
        resolved_theme = theme or self._theme
        had_trail = bool(self._trail) and (state != MoverState.ACTIVE or still_mode)
        if had_trail:
            self._trail.clear()
        if (
            self._state == state
            and abs(self._idle_ratio - clamped_ratio) < 1e-4
            and self._still_mode == still_mode
            and self._accent_hex == resolved_accent
            and self._theme == resolved_theme
            and self._locked == locked
            and not had_trail
        ):
            self._sync_fx_timer()
            return
        self._state = state
        self._idle_ratio = clamped_ratio
        self._still_mode = still_mode
        self._accent_hex = resolved_accent
        self._theme = resolved_theme
        self._locked = locked
        self._sync_fx_timer()
        self.update()

    def trigger_ping_bounce(self) -> None:
        self._bounce = 1.0
        if not self._bounce_timer.isActive():
            self._bounce_timer.start()
        self.update()

    def push_offset(self, dx: float, dy: float, max_drift: float = 45.0) -> None:
        nx = max(-1.0, min(1.0, dx / max(1.0, max_drift)))
        ny = max(-1.0, min(1.0, dy / max(1.0, max_drift)))
        self._trail.append((nx, ny))
        self.update()

    def _tick_bounce(self) -> None:
        self._bounce = max(0.0, self._bounce - 0.09)
        if self._bounce <= 0.0:
            self._bounce_timer.stop()
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt override)
        self._hovered = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt override)
        self._hovered = False
        self.update()

    def _color_at(self, u: float, is_rainbow: bool, use_theme_grad: bool, pri: QColor, sec: QColor, fallback: QColor) -> QColor:
        if is_rainbow:
            return QColor.fromHsl((round(self._phase) + round(u * 360.0)) % 360, 230, 168)
        if use_theme_grad:
            # Smooth cosine blend avoids a visible seam where u wraps 1 -> 0.
            f = 0.5 - 0.5 * math.cos(u * math.tau)
            return QColor(
                round(pri.red() + (sec.red() - pri.red()) * f),
                round(pri.green() + (sec.green() - pri.green()) * f),
                round(pri.blue() + (sec.blue() - pri.blue()) * f),
            )
        return QColor(fallback)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx = self.width() / 2.0
        cy = self.height() / 2.0 - 8.0
        press_dip = 1.5 if self.isDown() else 0.0
        rx = 85.0 + self._bounce * 2.2 - press_dip
        ry = 56.0 + self._bounce * 1.4 - press_dip * 0.6

        is_rainbow = self._theme == "rainbow" and self._state != MoverState.PAUSED and not self._locked
        _, theme_pri, theme_sec, _, _ = THEME_PRESETS.get(self._theme, THEME_PRESETS["rainbow"])
        pri_col, sec_col = QColor(theme_pri), QColor(theme_sec)
        use_theme_grad = not is_rainbow and self._state != MoverState.PAUSED and not self._locked
        accent = (
            QColor.fromHsl(round(self._phase) % 360, 230, 168)
            if is_rainbow
            else QColor(theme_pri if use_theme_grad else self._accent_hex)
        )

        # Trace starting at center crossover so WATCHING draws a natural figure-8 stroke.
        t0 = math.pi * 0.5
        segs = 96
        pts = [_lemniscate_point(cx, cy, rx, ry, t0 - (i / segs) * math.tau) for i in range(segs + 1)]
        full = _lemniscate_strand(cx, cy, rx, ry, 0.0, math.tau, steps=140)
        full.closeSubpath()
        over_arc = _lemniscate_strand(cx, cy, rx, ry, math.pi * 0.36, math.pi * 0.64, steps=28)

        # 1. Expanding ping ripple on keep-awake pulse.
        if self._bounce > 0.0:
            ripple = _lemniscate_strand(
                cx,
                cy,
                rx + (1.0 - self._bounce) * 10.0,
                ry + (1.0 - self._bounce) * 7.0,
                0.0,
                math.tau,
                steps=120,
            )
            ripple.closeSubpath()
            painter.save()
            painter.setOpacity(0.55 * self._bounce)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(accent, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(ripple)
            painter.restore()

        # 2. Clean molded figure-8 housing (single continuous loop, no pill seam at crossing).
        housing_w = 25.0 - press_dip
        rim_col = (
            QColor("#ff6b4a")
            if self._locked
            else accent
            if self._hovered and self._state != MoverState.PAUSED
            else QColor("#363630")
        )
        body_col = QColor("#22221e") if self._hovered else QColor("#1b1b18")
        groove_col = QColor("#10100e") if self._state != MoverState.PAUSED else QColor("#161614")

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(rim_col, housing_w + 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(full)
        painter.setPen(QPen(body_col, housing_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(full)
        painter.setPen(QPen(groove_col, 8.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(full)

        # Subtle recessed weave shadow across the under-strand at the center crossover.
        cross_shadow = QColor("#121210")
        cross_shadow.setAlpha(210)
        painter.setPen(QPen(cross_shadow, 11.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        painter.drawPath(over_arc)
        painter.setPen(QPen(groove_col, 8.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        painter.drawPath(over_arc)

        # 3. Live path-following progress ribbon & orbiting comet bead.
        bead_u: float | None = None
        bead_col = accent
        if self._locked:
            painter.setPen(QPen(QColor("#ff6b4a"), 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(full)
        elif self._state == MoverState.PAUSED:
            painter.setPen(QPen(QColor("#44423c"), 5.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(full)
            if self._accent_hex != "#57534e":
                bead_u = 0.0
                bead_col = QColor(self._accent_hex)
        elif self._state == MoverState.WATCHING:
            lit_segs = round(self._idle_ratio * segs)
            for i in range(lit_segs):
                u = i / segs
                col = self._color_at(u, is_rainbow, use_theme_grad, pri_col, sec_col, accent)
                painter.setPen(QPen(col, 7.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawLine(pts[i], pts[i + 1])
            if self._idle_ratio > 0.0:
                bead_u = self._idle_ratio
                bead_col = self._color_at(bead_u, is_rainbow, use_theme_grad, pri_col, sec_col, accent)
        else:
            # Blend onto the groove color at full opacity so overlapping round caps stay smooth.
            def _lit_col(u: float) -> tuple[QColor, float]:
                dist_behind = (comet_u - u) % 1.0
                base = self._color_at(u, is_rainbow, use_theme_grad, pri_col, sec_col, accent)
                if dist_behind <= tail_len:
                    strength = 1.0 - (dist_behind / tail_len)
                    mix = 0.45 + 0.55 * strength
                    width = 7.4 + 2.4 * strength
                else:
                    mix = 0.42
                    width = 6.2
                blended = QColor(
                    round(16 + (base.red() - 16) * mix),
                    round(16 + (base.green() - 16) * mix),
                    round(14 + (base.blue() - 14) * mix),
                )
                return blended, width

            comet_u = (self._phase / 360.0) % 1.0
            tail_len = 0.28
            for i in range(segs):
                col, width = _lit_col(i / segs)
                painter.setPen(QPen(col, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawLine(pts[i], pts[i + 1])
            # Re-lay over-strand segments right across the crossover so the weave reads crisply.
            painter.setPen(QPen(QColor(17, 17, 16, 175), 11.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawPath(_lemniscate_strand(cx, cy, rx, ry, math.pi * 0.44, math.pi * 0.56, steps=12))
            for i in list(range(segs - 6, segs)) + list(range(0, 6)):
                col, width = _lit_col(i / segs)
                painter.setPen(QPen(col, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawLine(pts[i], pts[i + 1])
            bead_u = comet_u
            bead_col = self._color_at(comet_u, is_rainbow, use_theme_grad, pri_col, sec_col, accent)

        if bead_u is not None:
            bpt = _lemniscate_point(cx, cy, rx, ry, t0 - bead_u * math.tau)
            halo = QColor(bead_col)
            halo.setAlpha(95)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(bpt, 8.5, 8.5)
            painter.setPen(QPen(bead_col, 2.0))
            painter.setBrush(QColor("#f4f1ea"))
            painter.drawEllipse(bpt, 4.4, 4.4)

        # 4. Tiny tilted cursor nestled below the center crossover (subtly wobbles in Orbit mode).
        ox, oy = (self._trail[-1][0] * 4.0, self._trail[-1][1] * 3.0) if (self._state == MoverState.ACTIVE and not self._still_mode and self._trail) else (0.0, 0.0)
        cur_col = QColor("#ff6b4a") if self._locked else QColor("#57534e") if (self._state == MoverState.PAUSED and self._accent_hex == "#57534e") else bead_col
        painter.save()
        painter.translate(cx + ox, self.height() - 18.0 + oy - self._bounce * 1.5)
        painter.rotate(-45.0)
        s = 11.5
        cursor = QPainterPath()
        cursor.moveTo(0.0, -s)
        cursor.lineTo(-s * 0.78, s * 0.42)
        cursor.lineTo(-s * 0.22, s * 0.24)
        cursor.lineTo(-s * 0.22, s * 0.90)
        cursor.lineTo(s * 0.22, s * 0.90)
        cursor.lineTo(s * 0.22, s * 0.24)
        cursor.lineTo(s * 0.78, s * 0.42)
        cursor.closeSubpath()
        painter.setPen(QPen(cur_col, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(cur_col)
        painter.drawPath(cursor)
        painter.restore()
        painter.end()


class ToggleSwitch(QCheckBox):
    """Tactile pill toggle switch matching the hardware aesthetic."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(36, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._accent = QColor("#34d399")
        self._rainbow = False

    def set_accent(self, hex_color: str, rainbow: bool = False) -> None:
        self._accent = QColor(hex_color)
        self._rainbow = rainbow
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        checked = self.isChecked()
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        if checked and self._rainbow:
            grad = QLinearGradient(0.0, 0.0, self.width(), 0.0)
            grad.setColorAt(0.0, QColor("#4ade80"))
            grad.setColorAt(0.35, QColor("#38bdf8"))
            grad.setColorAt(0.7, QColor("#c084fc"))
            grad.setColorAt(1.0, QColor("#f472b6"))
            p.setPen(QPen(QBrush(grad), 1.0))
            p.setBrush(QBrush(grad))
        else:
            p.setPen(QPen(self._accent if checked else QColor("#35352f"), 1.0))
            p.setBrush(self._accent if checked else QColor("#1f1f1c"))
        p.drawRoundedRect(rect, 9.5, 9.5)
        kx = self.width() - 16.0 if checked else 4.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#111110") if checked else QColor("#8c897f"))
        p.drawEllipse(QRectF(kx, 4.0, 12.0, 12.0))
        p.end()


class SlidingDeck(QWidget):
    """Fixed-viewport horizontal deck animating pages side by side."""

    def __init__(self, pages: list[QWidget], parent=None) -> None:
        super().__init__(parent)
        self._pages = pages
        self._index = 0
        self._anim_group: QParallelAnimationGroup | None = None
        for idx, page in enumerate(pages):
            page.setParent(self)
            page.setVisible(idx == 0)

    @property
    def index(self) -> int:
        return self._index

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().resizeEvent(event)
        rect = self.rect()
        for idx, page in enumerate(self._pages):
            page.setGeometry(rect)
            if idx == self._index and (self._anim_group is None or self._anim_group.state() != QParallelAnimationGroup.State.Running):
                page.move(0, 0)

    def set_index(self, idx: int, animate: bool = True) -> None:
        if not (0 <= idx < len(self._pages)):
            return
        prev = self._index
        self._index = idx
        if self._anim_group is not None:
            self._anim_group.stop()
            self._anim_group = None

        rect = self.rect()
        if not animate or not self.isVisible() or rect.width() <= 0 or idx == prev:
            for i, page in enumerate(self._pages):
                page.setGeometry(rect)
                page.move(0, 0)
                page.setVisible(i == idx)
            return

        direction = 1 if idx > prev else -1
        w = rect.width()
        outgoing = self._pages[prev]
        incoming = self._pages[idx]
        for i, page in enumerate(self._pages):
            page.setGeometry(rect)
            page.setVisible(i in (prev, idx))
        outgoing.move(0, 0)
        incoming.move(direction * w, 0)

        group = QParallelAnimationGroup(self)
        for widget, start_x, end_x in ((outgoing, 0, -direction * w), (incoming, direction * w, 0)):
            anim = QPropertyAnimation(widget, b"pos", group)
            anim.setDuration(220)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.setStartValue(QPoint(start_x, 0))
            anim.setEndValue(QPoint(end_x, 0))
            group.addAnimation(anim)

        def _finish() -> None:
            for i, page in enumerate(self._pages):
                page.setVisible(i == self._index)
                if i == self._index:
                    page.move(0, 0)

        group.finished.connect(_finish)
        self._anim_group = group
        group.start()


class NavRail(QFrame):
    """Bottom 3-tab rail with a sliding active accent indicator."""

    def __init__(self, labels: list[str], on_select, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("navRail")
        self.setFixedHeight(34)
        self._index = 0
        self._anim: QPropertyAnimation | None = None
        self.buttons: list[QPushButton] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(0)
        for idx, text in enumerate(labels):
            btn = QPushButton(text)
            btn.setObjectName("navTab")
            btn.setFixedHeight(31)
            btn.setAutoDefault(False)
            btn.setDefault(False)
            btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, i=idx: on_select(i))
            layout.addWidget(btn, 1)
            self.buttons.append(btn)

        self._indicator = QFrame(self)
        self._indicator.setObjectName("navIndicator")
        self._indicator.setFixedHeight(2)
        self.set_index(0, animate=False)

    def _indicator_pos(self, idx: int) -> tuple[int, int]:
        seg_w = self.width() / max(1, len(self.buttons))
        bar_w = max(24, round(seg_w * 0.42))
        x = round(idx * seg_w + (seg_w - bar_w) / 2.0)
        return x, bar_w

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().resizeEvent(event)
        x, bar_w = self._indicator_pos(self._index)
        self._indicator.setFixedWidth(bar_w)
        self._indicator.move(x, 0)

    def set_index(self, idx: int, animate: bool = True) -> None:
        self._index = idx
        for i, btn in enumerate(self.buttons):
            active = i == idx
            if btn.property("active") != active:
                btn.setProperty("active", active)
                btn.style().unpolish(btn)
                btn.style().polish(btn)
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        x, bar_w = self._indicator_pos(idx)
        self._indicator.setFixedWidth(bar_w)
        if not animate or not self.isVisible() or self.width() <= 0:
            self._indicator.move(x, 0)
            return
        anim = QPropertyAnimation(self._indicator, b"pos", self)
        anim.setDuration(220)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setStartValue(self._indicator.pos())
        anim.setEndValue(QPoint(x, 0))
        self._anim = anim
        anim.start()


class StatsBarChart(QWidget):
    """Stepped retro bar chart with hover tooltips for 7-day and 30-day saved time."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(58)
        self.setMouseTracking(True)
        self._bars: list[tuple[str, float]] = []
        self._theme = DEFAULT_THEME
        self._bar_rects: list[tuple[float, float, str, float]] = []

    def set_data(self, bars: list[tuple[str, float]], theme: str) -> None:
        if self._bars == bars and self._theme == theme:
            return
        self._bars = list(bars)
        self._theme = theme
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt override)
        mx = event.position().x()
        n = len(self._bar_rects)
        for idx, (x0, x1, label, secs) in enumerate(self._bar_rects):
            if x0 <= mx <= x1:
                day_tag = label if label else ("today" if idx == n - 1 else f"{n - 1 - idx}d ago")
                QToolTip.showText(event.globalPosition().toPoint(), f"{day_tag} · {format_duration(round(secs))}", self)
                return
        QToolTip.hideText()

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt override)
        QToolTip.hideText()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        self._bar_rects = []
        if not self._bars:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        show_labels = any(label for label, _ in self._bars)
        label_h = 15.0
        chart_h = h - label_h - 4.0
        max_v = max((v for _, v in self._bars), default=0.0)
        n = len(self._bars)
        gap = 6.0 if n <= 10 else 2.0
        bar_w = max(2.0, (w - gap * (n - 1)) / n)
        _, pri, sec, _, _ = THEME_PRESETS.get(self._theme, THEME_PRESETS["rainbow"])
        c1, c2 = QColor(pri), QColor(sec)

        font = p.font()
        font.setPointSize(7)
        font.setBold(True)
        p.setFont(font)

        for idx, (label, val) in enumerate(self._bars):
            x = idx * (bar_w + gap)
            self._bar_rects.append((x, x + bar_w + gap, label, val))
            is_today = idx == n - 1
            if max_v > 0.0 and val > 0.0:
                bh = max(6.0, (val / max_v) * chart_h)
                if self._theme == "rainbow":
                    col = QColor.fromHsl((120 + round(idx * 200 / max(1, n - 1))) % 360, 215, 165)
                else:
                    f = idx / max(1, n - 1)
                    col = QColor(
                        round(c1.red() + (c2.red() - c1.red()) * f),
                        round(c1.green() + (c2.green() - c1.green()) * f),
                        round(c1.blue() + (c2.blue() - c1.blue()) * f),
                    )
                if not is_today:
                    col.setAlpha(175)
            else:
                bh = 3.0
                col = QColor("#3a3a33" if is_today else "#242420")

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(x, chart_h - bh, bar_w, bh), min(3.0, bar_w / 2.0), min(3.0, bar_w / 2.0))
            if show_labels:
                p.setPen(QColor("#f4f1ea" if is_today else "#66645c"))
                p.drawText(
                    QRectF(x - 2.0, chart_h + 3.0, bar_w + 4.0, label_h),
                    int(Qt.AlignmentFlag.AlignCenter),
                    label,
                )

        if not show_labels:
            p.setPen(QColor("#66645c"))
            p.drawText(
                QRectF(0.0, chart_h + 3.0, w / 2.0, label_h),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                "30d ago",
            )
            p.setPen(QColor("#f4f1ea"))
            p.drawText(
                QRectF(w / 2.0, chart_h + 3.0, w / 2.0, label_h),
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                "today",
            )
        p.end()


class UpdateDialog(QDialog):
    """Dark in-app self-update dialog with version badge, notes card, and live progress."""

    def __init__(self, release: ReleaseInfo, icon: QIcon, stylesheet: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("updateDialog")
        self.setWindowTitle("INFM Update")
        self.setWindowIcon(icon)
        self.setStyleSheet(stylesheet)
        self.setFixedWidth(380)
        self._dl_start_t = 0.0

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(12)
        emblem = QLabel()
        emblem.setPixmap(icon.pixmap(44, 44))
        emblem.setFixedSize(44, 44)
        head.addWidget(emblem, alignment=Qt.AlignmentFlag.AlignTop)

        text_col = QVBoxLayout()
        text_col.setSpacing(6)
        self._title_lbl = QLabel("INFM Update Available")
        self._title_lbl.setObjectName("updateTitle")
        text_col.addWidget(self._title_lbl)

        badge_row = QHBoxLayout()
        badge_row.setSpacing(8)
        ver_pill = QLabel(f"v{APP_VERSION}  →  v{release.version}")
        ver_pill.setObjectName("updateVerPill")
        badge_row.addWidget(ver_pill)
        if release.size > 0:
            size_lbl = QLabel(f"{release.size / 1_048_576:.1f} MB")
            size_lbl.setObjectName("updateMeta")
            badge_row.addWidget(size_lbl)
        badge_row.addStretch(1)
        text_col.addLayout(badge_row)
        head.addLayout(text_col, 1)
        root.addLayout(head)

        if release.notes:
            notes_card = QFrame()
            notes_card.setObjectName("updateNotesCard")
            notes_layout = QVBoxLayout(notes_card)
            notes_layout.setContentsMargins(12, 10, 12, 10)
            notes_layout.setSpacing(4)
            notes_lbl = QLabel(release.notes)
            notes_lbl.setObjectName("updateNotesText")
            notes_lbl.setWordWrap(True)
            notes_layout.addWidget(notes_lbl)
            root.addWidget(notes_card)

        self._status_lbl = QLabel(
            "Downloads, verifies SHA-256, and restarts automatically."
            if release.is_setup_exe
            else "Open GitHub Releases to download the latest version."
        )
        self._status_lbl.setObjectName("updateMeta")
        self._status_lbl.setWordWrap(True)
        root.addWidget(self._status_lbl)

        self._progress = QProgressBar()
        self._progress.setObjectName("updateProgress")
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setTextVisible(False)
        self._progress.hide()
        root.addWidget(self._progress)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self._skip_btn = QPushButton("Skip version")
        self._skip_btn.setObjectName("updateSecondary")
        self._skip_btn.setFixedHeight(32)

        self._later_btn = QPushButton("Later")
        self._later_btn.setObjectName("updateSecondary")
        self._later_btn.setFixedHeight(32)

        self._update_btn = QPushButton("Update Now" if release.is_setup_exe else "Download from GitHub")
        self._update_btn.setObjectName("updatePrimary")
        self._update_btn.setFixedHeight(32)

        for btn in (self._skip_btn, self._later_btn, self._update_btn):
            btn.setAutoDefault(False)
            btn.setDefault(False)
            btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)

        btn_row.addWidget(self._skip_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(self._later_btn)
        btn_row.addWidget(self._update_btn)
        root.addLayout(btn_row)

    def buttons(self) -> list[QPushButton]:
        return [self._update_btn, self._skip_btn, self._later_btn]

    def set_progress(self, done: int, total: int) -> None:
        if self._dl_start_t <= 0.0:
            self._dl_start_t = time.monotonic()
        elapsed = max(0.25, time.monotonic() - self._dl_start_t)
        speed_mbs = (done / 1_048_576) / elapsed
        speed_text = f" · {speed_mbs:.1f} MB/s" if done > 262_144 else ""
        self._progress.show()
        if total > 0:
            pct = min(100, round(done * 100 / total))
            self._progress.setRange(0, 100)
            self._progress.setValue(pct)
            self._status_lbl.setText(
                f"Downloading update... {pct}% ({done / 1_048_576:.1f} / {total / 1_048_576:.1f} MB{speed_text})"
            )
        else:
            self._progress.setRange(0, 0)
            self._status_lbl.setText(f"Downloading update... {done / 1_048_576:.1f} MB{speed_text}")
        self.adjustSize()


def _migrate_legacy_settings(target: QSettings, legacy: QSettings | None = None) -> bool:
    """Copy old InfMouse QSettings into INFM once if the new store is empty."""
    if target.allKeys():
        return False
    source = legacy if legacy is not None else QSettings("InfMouse", "InfMouse")
    keys = source.allKeys()
    if not keys:
        return False
    for key in keys:
        target.setValue(key, source.value(key))
    target.sync()
    return True


def _format_clock(seconds: int) -> str:
    total = max(0, int(seconds))
    mins, secs = divmod(total, 60)
    if mins >= 60:
        hrs, mins = divmod(mins, 60)
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


class INFMWindow(QWidget):
    """Tactile pocket-hardware keep-awake window with side-by-side sliding views."""

    _update_check_ready = pyqtSignal(object, bool, bool)
    _update_download_progress = pyqtSignal(int, int)
    _update_download_done = pyqtSignal(str, str)

    def __init__(
        self,
        settings: QSettings | None = None,
        startup_subkey: str = RUN_KEY_PATH,
        check_updates: bool = True,
    ) -> None:
        super().__init__()
        self.setObjectName("rootWindow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowTitle("INFM")
        self.setFixedSize(296, 364)

        if settings is not None:
            self._settings = settings
        else:
            self._settings = QSettings("INFM", "INFM")
            _migrate_legacy_settings(self._settings)
        self._startup_subkey = startup_subkey
        self._check_updates_enabled = check_updates
        self._rng = random.Random()
        self._tracker = IdleStateTracker()
        self._stats = StatsTracker()
        self._stats_range = "day"
        self._last_stats_ms = int(time.monotonic() * 1000)
        self._last_stats_save_ms = self._last_stats_ms
        self._last_stats_strip_key: tuple | None = None
        self._last_stats_card_key: tuple | None = None
        self._quitting = False
        self._tray_notified = False
        self._checking_updates = False
        self._downloading_update = False
        self._download_cancelled = False
        self._active_release: ReleaseInfo | None = None
        self._update_dialog: UpdateDialog | None = None
        self._pending_path: list[tuple[int, int]] = []
        self._expected_step_pos: tuple[int, int] | None = None
        self._last_icon_key: tuple[MoverState, str, int | None] | None = None
        self._rainbow_icon_cache: dict[int, QIcon] = {}
        self._taskbar_overlay = TaskbarOverlay()
        self._awake_flag = False
        self._input_blocked = False
        self._session_locked = False
        self._resume_on_unlock: MoverState | None = None
        self._still_mode = True
        self._theme_key = DEFAULT_THEME
        self._hotkey_idx = 0
        self._hotkey_registered = False

        self._build_ui()
        self._load_settings()
        self._apply_theme_ui()
        self._idle_spin.valueChanged.connect(self._save_settings)
        self._interval_spin.valueChanged.connect(self._save_settings)
        self._radius_spin.valueChanged.connect(self._save_settings)
        self._build_tray()
        self._init_autostart()
        self._setup_timers()

        self._hwnd = int(self.winId())
        self._register_initial_hotkey()
        register_session_notification(self._hwnd)
        self._update_check_ready.connect(self._on_update_check_ready)
        self._update_download_progress.connect(self._on_download_progress)
        self._update_download_done.connect(self._on_download_done)
        self._refresh_ui(idle_ms=0)

    def _build_ui(self) -> None:
        apply_dark_palette(QApplication.instance())
        self.setStyleSheet(build_stylesheet(self._theme_key))

        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        # Compact status bar inside native titlebar (no duplicate min/close icons)
        header = QWidget()
        header.setFixedHeight(26)
        top_bar = QHBoxLayout(header)
        top_bar.setContentsMargins(14, 5, 10, 2)
        top_bar.setSpacing(6)
        self._status_led = QLabel()
        self._status_led.setObjectName("statusLed")
        self._status_led.setFixedSize(8, 8)
        top_bar.addWidget(self._status_led)

        self._status_tag = QLabel("WATCHING")
        self._status_tag.setObjectName("statusTag")
        self._status_tag.setMinimumWidth(68)
        top_bar.addWidget(self._status_tag)
        top_bar.addStretch(1)

        quit_btn = QPushButton("QUIT")
        quit_btn.setObjectName("quitLink")
        quit_btn.setFixedHeight(20)
        quit_btn.setAutoDefault(False)
        quit_btn.setDefault(False)
        quit_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        quit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        quit_btn.setToolTip("Quit INFM completely")
        quit_btn.clicked.connect(self.quit_app)
        top_bar.addWidget(quit_btn)
        shell.addWidget(header)

        # Fixed-viewport 3-page sliding deck (DIAL | STATS | TUNE)
        self._dial_page = self._build_dial_page()
        self._stats_page = self._build_stats_page()
        self._tune_page = self._build_tune_page()
        self._deck = SlidingDeck([self._dial_page, self._stats_page, self._tune_page])
        shell.addWidget(self._deck, 1)

        self._nav_rail = NavRail(["DIAL", "STATS", "TUNE"], self._set_page)
        shell.addWidget(self._nav_rail)

    def _build_dial_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 6, 14, 14)
        lay.setSpacing(0)

        self._hero_btn = MouseHeroButton()
        self._hero_btn.clicked.connect(self.toggle_pause)
        lay.addWidget(self._hero_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        lay.addSpacing(2)

        self._hero_timer = QLabel("00:15")
        self._hero_timer.setObjectName("heroTimer")
        self._hero_timer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._hero_timer)

        self._hero_sub = QLabel("Standing by · tap to pause")
        self._hero_sub.setObjectName("heroSub")
        self._hero_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._hero_sub)
        lay.addStretch(1)

        chip_row = QHBoxLayout()
        chip_row.setSpacing(8)
        self._mode_chip = QPushButton("◉ Still")
        self._mode_chip.setObjectName("flipChip")
        self._mode_chip.setFixedHeight(32)
        self._mode_chip.setAutoDefault(False)
        self._mode_chip.setDefault(False)
        self._mode_chip.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._mode_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mode_chip.clicked.connect(lambda: self._set_mode(not self._still_mode))
        chip_row.addWidget(self._mode_chip, 1)

        self._trigger_chip = QPushButton("◐ Auto")
        self._trigger_chip.setObjectName("flipChip")
        self._trigger_chip.setFixedHeight(32)
        self._trigger_chip.setAutoDefault(False)
        self._trigger_chip.setDefault(False)
        self._trigger_chip.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._trigger_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self._trigger_chip.clicked.connect(lambda: self._set_trigger_mode(not self._tracker.manual_mode))
        chip_row.addWidget(self._trigger_chip, 1)
        lay.addLayout(chip_row)
        lay.addSpacing(10)

        self._ticket_btn = QPushButton()
        self._ticket_btn.setObjectName("ticketBtn")
        self._ticket_btn.setFixedHeight(32)
        self._ticket_btn.setAutoDefault(False)
        self._ticket_btn.setDefault(False)
        self._ticket_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._ticket_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ticket_btn.setToolTip("Open escape stats")
        t_lay = QHBoxLayout(self._ticket_btn)
        t_lay.setContentsMargins(12, 0, 12, 0)
        t_lay.setSpacing(8)
        t_tag = QLabel("TODAY")
        t_tag.setObjectName("ticketTag")
        t_tag.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._ticket_val = QLabel("0 escapes yet")
        self._ticket_val.setObjectName("ticketVal")
        self._ticket_val.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        t_arr = QLabel("→")
        t_arr.setObjectName("ticketArrow")
        t_arr.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        t_lay.addWidget(t_tag)
        t_lay.addWidget(self._ticket_val)
        t_lay.addStretch(1)
        t_lay.addWidget(t_arr)
        self._ticket_btn.clicked.connect(lambda: self._set_page(1))
        lay.addWidget(self._ticket_btn)
        return page

    def _build_stats_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 4, 14, 8)
        lay.setSpacing(0)

        tab_row = QHBoxLayout()
        tab_row.setSpacing(12)
        self._stats_tab_btns: dict[str, QPushButton] = {}
        for key, label in (("day", "DAY"), ("week", "WEEK"), ("month", "MONTH")):
            btn = QPushButton(label)
            btn.setObjectName("rangeTab")
            btn.setFixedHeight(24)
            btn.setAutoDefault(False)
            btn.setDefault(False)
            btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, k=key: self._set_stats_range(k))
            tab_row.addWidget(btn)
            self._stats_tab_btns[key] = btn
        tab_row.addStretch(1)
        self._stats_period_lbl = QLabel("TODAY")
        self._stats_period_lbl.setObjectName("sectionTag")
        tab_row.addWidget(self._stats_period_lbl)
        lay.addLayout(tab_row)
        lay.addSpacing(6)

        self._stats_hero_val = QLabel("0s")
        self._stats_hero_val.setObjectName("statsHero")
        lay.addWidget(self._stats_hero_val)

        self._stats_rank_lbl = QLabel("DESK PRISONER · 0 escapes")
        self._stats_rank_lbl.setObjectName("statsRankLine")
        lay.addWidget(self._stats_rank_lbl)
        lay.addSpacing(2)

        self._stats_headline_lbl = QLabel("No escapes today. Did you actually work?")
        self._stats_headline_lbl.setObjectName("statsHeadline")
        self._stats_headline_lbl.setWordWrap(True)
        lay.addWidget(self._stats_headline_lbl)
        lay.addSpacing(6)

        self._stats_chart = StatsBarChart()
        lay.addWidget(self._stats_chart)
        lay.addStretch(1)

        div = QFrame()
        div.setObjectName("hairline")
        lay.addWidget(div)
        lay.addSpacing(6)

        cols = QHBoxLayout()
        cols.setSpacing(8)
        self._stats_vals: dict[str, QLabel] = {}
        for key, title in (("saves", "ESCAPES"), ("longest", "LONGEST"), ("streak", "STREAK")):
            col = QVBoxLayout()
            col.setSpacing(1)
            k_lbl = QLabel(title)
            k_lbl.setObjectName("statsKey")
            v_lbl = QLabel("0")
            v_lbl.setObjectName("statsVal")
            col.addWidget(k_lbl)
            col.addWidget(v_lbl)
            cols.addLayout(col, 1)
            self._stats_vals[key] = v_lbl
        lay.addLayout(cols)
        lay.addSpacing(6)

        self._stats_receipt_lbl = QLabel("0 coffees · 0 fake alibis · untouched")
        self._stats_receipt_lbl.setObjectName("statsReceipt")
        self._stats_receipt_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._stats_receipt_lbl.setWordWrap(True)
        lay.addWidget(self._stats_receipt_lbl)
        return page

    def _build_tune_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 5, 14, 6)
        lay.setSpacing(0)

        sec_settings = QLabel("SETTINGS")
        sec_settings.setObjectName("sectionTag")
        lay.addWidget(sec_settings)
        lay.addSpacing(2)

        self._idle_spin = StepperSpin(3, 600, 15, " s")
        self._interval_spin = StepperSpin(2, 300, 8, " s")
        self._radius_spin = StepperSpin(8, 150, 28, " px")
        self._hotkey_btn = QPushButton("Ctrl + Alt + M")
        self._hotkey_btn.setObjectName("hotkeyChip")
        self._hotkey_btn.setFixedHeight(23)
        self._hotkey_btn.setAutoDefault(False)
        self._hotkey_btn.setDefault(False)
        self._hotkey_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._hotkey_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hotkey_btn.clicked.connect(self._cycle_hotkey)

        self._startup_chk = ToggleSwitch()
        self._startup_chk.clicked.connect(self._set_autostart)

        rows = (
            ("Idle wait", self._idle_spin),
            ("Ping every", self._interval_spin),
            ("Orbit size", self._radius_spin),
            ("Hotkey", self._hotkey_btn),
            ("Launch on boot", self._startup_chk),
        )
        for idx, (label, widget) in enumerate(rows):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            row_w = QWidget()
            row_w.setFixedHeight(31)
            row_w.setLayout(row)
            lbl = QLabel(label)
            lbl.setObjectName("rowLabel")
            row.addWidget(lbl)
            row.addStretch(1)
            row.addWidget(widget)
            lay.addWidget(row_w)
            if idx < len(rows) - 1:
                line = QFrame()
                line.setObjectName("hairline")
                lay.addWidget(line)

        lay.addSpacing(8)
        sec_color = QLabel("DIAL COLOR")
        sec_color.setObjectName("sectionTag")
        lay.addWidget(sec_color)
        lay.addSpacing(5)

        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(8)
        self._swatch_btns: dict[str, QPushButton] = {}
        for key, (label, _, _, _, _) in THEME_PRESETS.items():
            swatch = QPushButton()
            swatch.setObjectName("swatchBtn")
            swatch.setFixedSize(24, 24)
            swatch.setAutoDefault(False)
            swatch.setDefault(False)
            swatch.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            swatch.setIcon(make_swatch_icon(key, 16))
            swatch.setCursor(Qt.CursorShape.PointingHandCursor)
            swatch.setToolTip(label)
            swatch.clicked.connect(lambda _checked=False, k=key: self._set_theme(k))
            swatch_row.addWidget(swatch)
            self._swatch_btns[key] = swatch
        swatch_row.addStretch(1)
        lay.addLayout(swatch_row)

        lay.addStretch(1)
        footer_line = QFrame()
        footer_line.setObjectName("hairline")
        lay.addWidget(footer_line)
        lay.addSpacing(5)

        about_row = QHBoxLayout()
        about_row.setSpacing(8)
        self._about_label = QLabel(f"INFM v{APP_VERSION}")
        self._about_label.setObjectName("verLabel")
        about_row.addWidget(self._about_label)
        about_row.addStretch(1)

        self._feedback_btn = QPushButton(f"{APP_AUTHOR} · Feedback ↗")
        self._feedback_btn.setObjectName("creditLink")
        self._feedback_btn.setAutoDefault(False)
        self._feedback_btn.setDefault(False)
        self._feedback_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._feedback_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._feedback_btn.setToolTip(f"mailto:{FEEDBACK_EMAIL}")
        self._feedback_btn.clicked.connect(self._open_feedback)
        about_row.addWidget(self._feedback_btn)
        lay.addLayout(about_row)
        return page

    def _build_tray(self) -> None:
        self._tray = QSystemTrayIcon(self)
        self._tray.activated.connect(self._on_tray_activated)

        menu = QMenu(self)
        self._tray_status_action = QAction("Status: Watching", self)
        self._tray_status_action.setEnabled(False)
        menu.addAction(self._tray_status_action)
        menu.addSeparator()

        self._tray_toggle_action = QAction("Pause", self)
        self._tray_toggle_action.triggered.connect(self.toggle_pause)
        menu.addAction(self._tray_toggle_action)

        show_action = QAction("Show Window", self)
        show_action.triggered.connect(self._show_window)
        menu.addAction(show_action)

        self._tray_autostart_action = QAction("Start with Windows", self)
        self._tray_autostart_action.setCheckable(True)
        self._tray_autostart_action.triggered.connect(self._set_autostart)
        menu.addAction(self._tray_autostart_action)

        self._tray_manual_action = QAction("Manual Trigger", self)
        self._tray_manual_action.setCheckable(True)
        self._tray_manual_action.triggered.connect(self._set_trigger_mode)
        menu.addAction(self._tray_manual_action)

        check_update_action = QAction("Check for Updates", self)
        check_update_action.triggered.connect(lambda: self.check_for_updates(manual=True))
        menu.addAction(check_update_action)

        menu.addSeparator()
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self.quit_app)
        menu.addAction(quit_action)

        self._tray.setContextMenu(menu)
        self._tray.show()

    def _setup_timers(self) -> None:
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(250)
        self._poll_timer.timeout.connect(self._on_poll)
        self._poll_timer.start()

        self._step_timer = QTimer(self)
        self._step_timer.setInterval(16)
        self._step_timer.timeout.connect(self._on_step)

        self._update_init_timer = QTimer(self)
        self._update_init_timer.setSingleShot(True)
        self._update_init_timer.setInterval(4000)
        self._update_init_timer.timeout.connect(lambda: self.check_for_updates(manual=False))

        self._update_repeat_timer = QTimer(self)
        self._update_repeat_timer.setInterval(12 * 60 * 60 * 1000)
        self._update_repeat_timer.timeout.connect(lambda: self.check_for_updates(manual=False))

        if self._check_updates_enabled:
            self._update_init_timer.start()
            self._update_repeat_timer.start()

    def _set_page(self, idx: int, animate: bool = True) -> None:
        self._deck.set_index(idx, animate=animate)
        self._nav_rail.set_index(idx, animate=animate)
        if idx == 1:
            self._last_stats_card_key = None
            self._refresh_stats_ui()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt override)
        if not isinstance(QApplication.focusWidget(), QSpinBox):
            if event.key() == Qt.Key.Key_Right:
                self._set_page((self._deck.index + 1) % 3)
                return
            if event.key() == Qt.Key.Key_Left:
                self._set_page((self._deck.index - 1) % 3)
                return
        super().keyPressEvent(event)

    def _apply_theme_ui(self) -> None:
        self.setStyleSheet(build_stylesheet(self._theme_key))
        _, pri, _, _, _ = THEME_PRESETS[self._theme_key]
        self._startup_chk.set_accent(pri, rainbow=self._theme_key == "rainbow")
        for key, btn in self._swatch_btns.items():
            selected = key == self._theme_key
            if btn.property("selected") != selected:
                btn.setProperty("selected", selected)
                btn.style().unpolish(btn)
                btn.style().polish(btn)

    def _set_theme(self, theme_key: str) -> None:
        if theme_key not in THEME_PRESETS:
            return
        self._theme_key = theme_key
        self._apply_theme_ui()
        self._save_settings()
        self._refresh_ui(idle_ms=get_idle_info()[0])

    def _open_feedback(self) -> None:
        QDesktopServices.openUrl(QUrl(f"mailto:{FEEDBACK_EMAIL}?subject=INFM%20v{APP_VERSION}%20Feedback"))

    def _load_settings(self) -> None:
        self._still_mode = self._settings.value("still_mode", True, type=bool)
        manual_mode = self._settings.value("manual_mode", False, type=bool)
        self._tracker.set_manual_mode(manual_mode)
        if manual_mode:
            self._still_mode = True
        idle_wait = self._settings.value("idle_wait", 15, type=int)
        interval = self._settings.value("interval", 8, type=int)
        circle_radius = self._settings.value("circle_radius", 28, type=int)
        hotkey_idx = self._settings.value("hotkey_idx", 0, type=int)
        self._idle_spin.setValue(max(3, min(600, idle_wait)))
        self._interval_spin.setValue(max(2, min(300, interval)))
        self._radius_spin.setValue(max(8, min(150, circle_radius)))
        saved_theme = self._settings.value("theme", DEFAULT_THEME, type=str)
        self._theme_key = saved_theme if saved_theme in THEME_PRESETS else DEFAULT_THEME
        self._hotkey_idx = hotkey_idx if 0 <= hotkey_idx < len(HOTKEY_PRESETS) else 0
        self._stats.load(self._settings.value("stats_daily", "", type=str))

    def _save_stats(self) -> None:
        self._settings.setValue("stats_daily", self._stats.dump())
        self._last_stats_save_ms = int(time.monotonic() * 1000)

    def _save_settings(self) -> None:
        self._settings.setValue("still_mode", self._still_mode)
        self._settings.setValue("manual_mode", self._tracker.manual_mode)
        self._settings.setValue("idle_wait", self._idle_spin.value())
        self._settings.setValue("interval", self._interval_spin.value())
        self._settings.setValue("circle_radius", self._radius_spin.value())
        self._settings.setValue("theme", self._theme_key)
        self._settings.setValue("hotkey_idx", self._hotkey_idx)

    def check_for_updates(self, manual: bool = False) -> None:
        """Query GitHub Releases in the background and emit results onto the GUI thread."""
        if self._quitting or self._checking_updates:
            return
        self._checking_updates = True

        def _worker() -> None:
            release: ReleaseInfo | None = None
            failed = False
            try:
                release = fetch_latest_github_release()
            except Exception:
                failed = True
            if not self._quitting:
                self._update_check_ready.emit(release, manual, failed)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_update_check_ready(self, release: object, manual: bool, failed: bool) -> None:
        self._checking_updates = False
        if self._quitting:
            return
        if isinstance(release, ReleaseInfo):
            skipped = self._settings.value("skipped_version", "", type=str)
            if not manual and skipped == release.version:
                return
            self._show_update_popup(release)
        elif manual:
            msg = "Could not check GitHub Releases right now." if failed else f"You are running the latest version (v{APP_VERSION})."
            self._tray.showMessage("INFM Updates", msg, QSystemTrayIcon.MessageIcon.Information, 3000)

    def _show_update_popup(self, release: ReleaseInfo) -> None:
        if self._update_dialog is not None and self._update_dialog.isVisible():
            self._update_dialog.raise_()
            self._update_dialog.activateWindow()
            return
        self._active_release = release
        self._download_cancelled = False
        dlg = UpdateDialog(release, self.windowIcon(), self.styleSheet(), self if self.isVisible() else None)

        def _on_update_clicked() -> None:
            if not release.is_setup_exe:
                QDesktopServices.openUrl(QUrl(release.download_url))
                dlg.accept()
                return
            if dlg._update_btn.text() == "Open GitHub":
                QDesktopServices.openUrl(QUrl(release.download_url))
                dlg.accept()
                return
            self._start_in_app_update(release, dlg)

        def _on_skip_clicked() -> None:
            self._settings.setValue("skipped_version", release.version)
            dlg.reject()

        def _on_later_clicked() -> None:
            if self._downloading_update:
                self._download_cancelled = True
            dlg.reject()

        def _on_finished(_result: int) -> None:
            if self._downloading_update:
                self._download_cancelled = True
            self._update_dialog = None

        dlg._update_btn.clicked.connect(_on_update_clicked)
        dlg._skip_btn.clicked.connect(_on_skip_clicked)
        dlg._later_btn.clicked.connect(_on_later_clicked)
        dlg.finished.connect(_on_finished)
        self._update_dialog = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _start_in_app_update(self, release: ReleaseInfo, dlg: UpdateDialog) -> None:
        if self._downloading_update:
            return
        self._downloading_update = True
        self._download_cancelled = False
        dlg._update_btn.setEnabled(False)
        dlg._update_btn.setText("Downloading...")
        dlg._skip_btn.setEnabled(False)
        dlg._later_btn.setText("Cancel")
        dlg.set_progress(0, release.size)

        def _worker() -> None:
            try:
                path = download_release_installer(
                    release,
                    on_progress=lambda d, t: self._update_download_progress.emit(d, t) if not self._quitting else None,
                    is_cancelled=lambda: self._quitting or self._download_cancelled,
                )
                err = ""
            except Exception as exc:
                path, err = "", str(exc) or "Download failed"
            if not self._quitting:
                self._update_download_done.emit(path, err)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_download_progress(self, done: int, total: int) -> None:
        if self._update_dialog is not None and self._downloading_update:
            self._update_dialog.set_progress(done, total)

    def _on_download_done(self, installer_path: str, error_msg: str) -> None:
        self._downloading_update = False
        if self._quitting:
            return
        dlg = self._update_dialog
        if error_msg or not installer_path:
            if dlg is not None and not self._download_cancelled:
                dlg._status_lbl.setText(f"Update failed: {error_msg}. You can download manually from GitHub.")
                dlg._progress.hide()
                dlg._update_btn.setText("Open GitHub")
                dlg._update_btn.setEnabled(True)
                dlg._skip_btn.setEnabled(True)
                dlg._later_btn.setText("Close")
                dlg.adjustSize()
            return
        if dlg is not None:
            dlg._progress.setRange(0, 0)
            dlg._status_lbl.setText("Installing update and restarting INFM...")
            dlg._later_btn.setEnabled(False)
            dlg.adjustSize()
        QApplication.processEvents()
        launch_silent_update(installer_path, get_installed_relaunch_exe())
        self.quit_app()

    def _init_autostart(self) -> None:
        cmd = get_startup_command(__file__)
        if is_autostart_enabled(value_name=LEGACY_STARTUP_VALUE_NAME, subkey=self._startup_subkey):
            set_autostart_enabled(False, value_name=LEGACY_STARTUP_VALUE_NAME, subkey=self._startup_subkey)
            set_autostart_enabled(True, command=cmd, subkey=self._startup_subkey)
        if getattr(sys, "frozen", False):
            if not self._settings.contains("autostart_initialized"):
                set_autostart_enabled(True, command=cmd, subkey=self._startup_subkey)
                self._settings.setValue("autostart_initialized", True)
            elif is_autostart_enabled(subkey=self._startup_subkey):
                set_autostart_enabled(True, command=cmd, subkey=self._startup_subkey)
        self._sync_autostart_ui()

    def _sync_autostart_ui(self) -> None:
        enabled = is_autostart_enabled(subkey=self._startup_subkey)
        self._startup_chk.setChecked(enabled)
        self._tray_autostart_action.setChecked(enabled)

    def _set_autostart(self, enabled: bool) -> None:
        set_autostart_enabled(
            enabled,
            command=get_startup_command(__file__),
            subkey=self._startup_subkey,
        )
        self._settings.setValue("autostart_initialized", True)
        self._sync_autostart_ui()

    def _current_hotkey_label(self) -> str:
        return HOTKEY_PRESETS[self._hotkey_idx][0] if self._hotkey_registered else "No hotkey"

    def _register_initial_hotkey(self) -> None:
        order = [self._hotkey_idx] + [i for i in range(len(HOTKEY_PRESETS)) if i != self._hotkey_idx]
        for idx in order:
            _, mods, vk = HOTKEY_PRESETS[idx]
            if register_hotkey(self._hwnd, HOTKEY_ID, mods, vk):
                self._hotkey_idx = idx
                self._hotkey_registered = True
                return
        self._hotkey_registered = False

    def _cycle_hotkey(self) -> None:
        unregister_hotkey(self._hwnd, HOTKEY_ID)
        self._hotkey_registered = False
        for step in range(1, len(HOTKEY_PRESETS) + 1):
            idx = (self._hotkey_idx + step) % len(HOTKEY_PRESETS)
            _, mods, vk = HOTKEY_PRESETS[idx]
            if register_hotkey(self._hwnd, HOTKEY_ID, mods, vk):
                self._hotkey_idx = idx
                self._hotkey_registered = True
                self._save_settings()
                break
        self._refresh_ui(idle_ms=get_idle_info()[0])

    def _set_stats_range(self, range_key: str) -> None:
        if range_key not in ("day", "week", "month"):
            return
        self._stats_range = range_key
        self._last_stats_card_key = None
        self._refresh_stats_ui()

    def _refresh_stats_ui(self) -> None:
        today = date.today()
        today_key = today.isoformat()
        today_bucket = self._stats.days.get(today_key, [0, 0, 0, 0])
        today_saves, today_saved_s = today_bucket[0], today_bucket[1] // 1000
        strip_key = (today_key, today_saves, today_saved_s)
        if strip_key != self._last_stats_strip_key:
            self._last_stats_strip_key = strip_key
            if today_saves <= 0:
                self._ticket_val.setText("0 escapes yet")
            else:
                self._ticket_val.setText(f"{today_saves}× · {format_duration(today_saved_s)}")

        if self._deck.index != 1:
            return

        for key, btn in self._stats_tab_btns.items():
            active = key == self._stats_range
            if btn.property("active") != active:
                btn.setProperty("active", active)
                btn.style().unpolish(btn)
                btn.style().polish(btn)

        info = self._stats.summary(self._stats_range, today=today)
        card_key = (
            self._stats_range,
            self._theme_key,
            today_key,
            info["saves"],
            info["saved_s"],
            info["pings"],
            info["longest_s"],
            info["streak"],
        )
        if card_key == self._last_stats_card_key:
            return
        self._last_stats_card_key = card_key

        escapes = int(info["saves"])
        saved_s = int(info["saved_s"])
        dur_text = format_duration(saved_s)
        self._stats_hero_val.setText(dur_text)
        self._stats_period_lbl.setText({"day": "TODAY", "week": "7 DAYS", "month": "30 DAYS"}[self._stats_range])
        esc_word = "escape" if escapes == 1 else "escapes"
        self._stats_rank_lbl.setText(f"{str(info['rank']).upper()} · {escapes} {esc_word}")
        # Keep durations like "3h 03m." together when wrapping the headline.
        self._stats_headline_lbl.setText(str(info["headline"]).replace(dur_text, dur_text.replace(" ", "\u00a0")))
        self._stats_vals["saves"].setText(f"{escapes}×")
        self._stats_vals["longest"].setText(format_duration(int(info["longest_s"])))
        self._stats_vals["streak"].setText(f"{info['streak']}d")
        self._stats_chart.set_data(info["bars"], self._theme_key)
        pings = int(info["pings"])
        if saved_s <= 0:
            receipt = "0 coffees · 0 fake alibis · untouched"
        elif saved_s < 1200:
            receipt = f"≈ {saved_s // 30} reels · {pings} fake nudges"
        elif saved_s < 7200:
            receipt = f"≈ {saved_s / 240:.1f} coffees · {saved_s / 1200:.1f} naps · {pings} nudges"
        else:
            receipt = f"≈ {saved_s / 1320:.1f} sitcom eps · {saved_s / 240:.0f} coffees · {pings} nudges"
        self._stats_receipt_lbl.setText(receipt)

    def _set_mode(self, still: bool) -> None:
        if self._tracker.manual_mode and not still:
            return
        self._still_mode = still
        if still:
            self._abort_motion()
        self._save_settings()
        self._refresh_ui(idle_ms=get_idle_info()[0])

    def _set_trigger_mode(self, manual: bool) -> None:
        if manual:
            self._still_mode = True
            self._abort_motion()
        new_state = self._tracker.set_manual_mode(manual)
        if new_state != MoverState.ACTIVE:
            self._abort_motion()
            self._stats.end_session()
            if self._stats.dirty:
                self._save_stats()
            self._sync_keep_awake(False)
            self._input_blocked = False
        self._save_settings()
        self._refresh_ui(idle_ms=get_idle_info()[0])

    def _is_still_mode(self) -> bool:
        return self._still_mode

    def _sync_keep_awake(self, active: bool) -> None:
        if active != self._awake_flag:
            set_keep_awake(active)
            self._awake_flag = active

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.isVisible():
                self.hide()
            else:
                self._show_window()

    def _show_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def toggle_pause(self) -> None:
        if self._session_locked:
            return
        now_ms = int(time.monotonic() * 1000)
        _, input_tick = get_idle_info()
        new_state = self._tracker.toggle_pause(
            now_ms=now_ms,
            cursor_pos=get_cursor_pos(),
            input_tick=input_tick,
        )
        self._input_blocked = False
        if new_state == MoverState.PAUSED:
            self._abort_motion()
            self._stats.end_session()
            if self._stats.dirty:
                self._save_stats()
            self._sync_keep_awake(False)
            self._refresh_ui(idle_ms=get_idle_info()[0])
        elif new_state == MoverState.ACTIVE:
            self._on_poll()
        else:
            self._refresh_ui(idle_ms=get_idle_info()[0])

    def on_session_lock_changed(self, locked: bool) -> None:
        """Stop keep-awake when Windows locks and restore previous state on unlock."""
        if locked:
            if self._session_locked:
                return
            self._session_locked = True
            self._resume_on_unlock = self._tracker.state
            self._abort_motion()
            self._stats.end_session()
            if self._stats.dirty:
                self._save_stats()
            self._sync_keep_awake(False)
            self._input_blocked = False
            self._tracker.state = MoverState.PAUSED
            self._tracker.anchor = None
            self._refresh_ui(idle_ms=0)
            return

        if not self._session_locked:
            return
        self._session_locked = False
        self._last_stats_ms = int(time.monotonic() * 1000)
        prev = self._resume_on_unlock
        self._resume_on_unlock = None
        if prev in (MoverState.WATCHING, MoverState.ACTIVE):
            if self._tracker.manual_mode:
                if prev == MoverState.ACTIVE:
                    now_ms = int(time.monotonic() * 1000)
                    _, input_tick = get_idle_info()
                    self._tracker._activate(now_ms, get_cursor_pos(), input_tick)
                    self._on_poll()
                    return
            else:
                self._tracker.state = MoverState.WATCHING
                self._tracker.anchor = None
        self._refresh_ui(idle_ms=get_idle_info()[0])

    def _abort_motion(self) -> None:
        self._step_timer.stop()
        self._pending_path.clear()
        self._expected_step_pos = None

    def _on_poll(self) -> None:
        if self._step_timer.isActive() or self._session_locked:
            return

        now_ms = int(time.monotonic() * 1000)
        dt_ms = max(0, now_ms - self._last_stats_ms)
        self._last_stats_ms = now_ms
        today_key = date.today().isoformat()
        was_active = self._tracker.state == MoverState.ACTIVE
        idle_ms, input_tick = get_idle_info()
        cursor_pos = get_cursor_pos()
        action_done = False

        should_move = self._tracker.evaluate(
            now_ms=now_ms,
            idle_ms=idle_ms,
            input_tick=input_tick,
            cursor_pos=cursor_pos,
            idle_threshold_s=float(self._idle_spin.value()),
        )
        if self._tracker.state != MoverState.ACTIVE:
            self._input_blocked = False
        self._sync_keep_awake(self._tracker.state == MoverState.ACTIVE)

        if should_move and self._tracker.anchor is not None:
            if self._still_mode:
                if send_zero_move():
                    self._input_blocked = False
                    _, after_tick = get_idle_info()
                    self._tracker.note_self_move_finished(
                        now_ms=now_ms,
                        cursor_pos=get_cursor_pos(),
                        input_tick=after_tick,
                        base_interval_s=float(self._interval_spin.value()),
                        rng=self._rng,
                    )
                    self._stats.record_action(today_key)
                    action_done = True
                    self._hero_btn.trigger_ping_bounce()
                    idle_ms = 0
                else:
                    self._input_blocked = True
                    self._tracker.next_move_at_ms = now_ms + 2000
            else:
                bounds = get_monitor_bounds_at(cursor_pos[0], cursor_pos[1])
                steps = self._rng.randint(24, 34)
                self._pending_path = generate_circle_path(
                    cursor_pos,
                    radius=self._radius_spin.value(),
                    bounds=bounds,
                    steps=steps,
                    rng=self._rng,
                )
                self._expected_step_pos = cursor_pos
                self._step_timer.start()

        if self._tracker.state != MoverState.ACTIVE:
            self._stats.tick(today_key, 0, active=False)
        elif not self._input_blocked:
            self._stats.tick(today_key, dt_ms if was_active else 0, active=True)
        if self._stats.dirty and (
            action_done or self._tracker.state != MoverState.ACTIVE or now_ms - self._last_stats_save_ms >= 30_000
        ):
            self._save_stats()

        self._refresh_ui(idle_ms=idle_ms)

    def _on_step(self) -> None:
        if self._tracker.state != MoverState.ACTIVE or not self._pending_path:
            self._abort_motion()
            return

        cur = get_cursor_pos()
        if self._expected_step_pos is not None:
            if abs(cur[0] - self._expected_step_pos[0]) > 8 or abs(cur[1] - self._expected_step_pos[1]) > 8:
                self._abort_motion()
                if self._tracker.manual_mode:
                    self._tracker.anchor = cur
                    self._tracker.last_known_pos = cur
                    self._tracker.next_move_at_ms = int(time.monotonic() * 1000) + 2000
                else:
                    self._tracker.cancel_active_to_watching()
                self._refresh_ui(idle_ms=get_idle_info()[0])
                return

        next_pt = self._pending_path.pop(0)
        if not move_mouse_to(next_pt[0], next_pt[1]):
            self._abort_motion()
            self._input_blocked = True
            self._tracker.next_move_at_ms = int(time.monotonic() * 1000) + 2000
            self._refresh_ui(idle_ms=get_idle_info()[0])
            return
        self._input_blocked = False
        self._expected_step_pos = next_pt
        if self._tracker.anchor is not None:
            self._hero_btn.push_offset(
                next_pt[0] - self._tracker.anchor[0],
                next_pt[1] - self._tracker.anchor[1],
                max_drift=float(max(10, self._radius_spin.value() * 2)),
            )

        if not self._pending_path:
            self._step_timer.stop()
            self._expected_step_pos = None
            now_ms = int(time.monotonic() * 1000)
            _, input_tick = get_idle_info()
            self._tracker.note_self_move_finished(
                now_ms=now_ms,
                cursor_pos=get_cursor_pos(),
                input_tick=input_tick,
                base_interval_s=float(self._interval_spin.value()),
                rng=self._rng,
            )
            self._stats.record_action(date.today().isoformat())
            self._save_stats()
            self._hero_btn.trigger_ping_bounce()
            self._refresh_ui(idle_ms=0)

    def _refresh_ui(self, idle_ms: int) -> None:
        state = self._tracker.state
        hotkey = self._current_hotkey_label()
        wait_s = self._idle_spin.value()
        moves = self._tracker.moves_done
        unit = ("ping" if moves == 1 else "pings") if self._still_mode else ("move" if moves == 1 else "moves")

        _, pri, _, _, _ = THEME_PRESETS.get(self._theme_key, THEME_PRESETS[DEFAULT_THEME])
        if self._session_locked:
            idle_ratio = 0.0
            self._hero_timer.setText("LOCKED")
            self._hero_sub.setText("Paused until you unlock")
            tray_state = "Locked"
            toggle_text = "Locked"
            led_key, dial_accent = "locked", "#ff6b4a"
        elif state == MoverState.ACTIVE:
            idle_ratio = 1.0
            self._hero_timer.setText(_format_clock(self._stats._session_ms // 1000))
            mode_suffix = " (Manual)" if self._tracker.manual_mode else ""
            if self._input_blocked:
                self._hero_sub.setText("OS blocked input · retrying")
                tray_state = "Active (OS blocked)"
            elif self._step_timer.isActive():
                self._hero_sub.setText(f"Orbiting gently · {moves} {unit}")
                tray_state = f"Active{mode_suffix}"
            else:
                rem_s = max(0, (self._tracker.next_move_at_ms - int(time.monotonic() * 1000) + 999) // 1000)
                self._hero_sub.setText(f"{moves} {unit} · next in {rem_s}s")
                tray_state = f"Active{mode_suffix}"
            toggle_text = "Stop" if self._tracker.manual_mode else "Pause"
            led_key, dial_accent = "active", pri
        elif state == MoverState.WATCHING:
            idle_ratio = min(1.0, idle_ms / max(1, wait_s * 1000))
            rem_wait = max(0, wait_s - idle_ms // 1000)
            self._hero_timer.setText(_format_clock(rem_wait))
            self._hero_sub.setText("Standing by · tap to pause")
            tray_state = "Watching"
            toggle_text = "Pause"
            led_key, dial_accent = "watching", pri
        elif self._tracker.manual_mode:
            idle_ratio = 0.0
            self._hero_timer.setText("READY")
            self._hero_sub.setText("Tap or press hotkey to go")
            tray_state = "Manual standby"
            toggle_text = "Start"
            led_key, dial_accent = "manual", pri
        else:
            idle_ratio = 0.0
            self._hero_timer.setText("PAUSED")
            self._hero_sub.setText("Off duty · tap to wake")
            tray_state = "Paused"
            toggle_text = "Resume"
            led_key, dial_accent = "paused", "#57534e"

        self._hero_btn.set_status(
            state,
            idle_ratio,
            self._still_mode,
            accent_hex=dial_accent,
            theme=self._theme_key,
            locked=self._session_locked,
        )
        for widget in (self._status_led, self._status_tag):
            if widget.property("ledState") != led_key:
                widget.setProperty("ledState", led_key)
                widget.style().unpolish(widget)
                widget.style().polish(widget)
        status_text = {"active": "AWAKE", "watching": "WATCHING", "manual": "MANUAL", "locked": "LOCKED", "paused": "PAUSED"}[led_key]
        if self._status_tag.text() != status_text:
            self._status_tag.setText(status_text)

        manual = self._tracker.manual_mode
        self._mode_chip.setText("◉ Still" if self._still_mode else "◎ Orbit")
        self._trigger_chip.setText("◑ Manual" if manual else "◐ Auto")
        for btn, is_alt in ((self._mode_chip, not self._still_mode), (self._trigger_chip, manual)):
            if btn.property("alt") != is_alt:
                btn.setProperty("alt", is_alt)
                btn.style().unpolish(btn)
                btn.style().polish(btn)

        self._idle_spin.setEnabled(not manual)
        self._mode_chip.setEnabled(not manual)
        self._mode_chip.setToolTip("Orbit mode is only available in Auto mode" if manual else "Switch between Still and Orbit")
        self._trigger_chip.setToolTip("Switch between Auto idle detection and Manual control")
        self._radius_spin.setEnabled(not self._still_mode and not manual)
        self._tray_manual_action.setChecked(manual)
        self._hotkey_btn.setText(hotkey)
        self._hotkey_btn.setToolTip(
            "Global pause/resume hotkey (click to switch)"
            if self._hotkey_registered
            else "No global hotkey available (click to retry)"
        )
        self._tray_toggle_action.setEnabled(not self._session_locked)
        self._tray_toggle_action.setText(f"{toggle_text} ({hotkey})" if self._hotkey_registered else toggle_text)
        self._tray_status_action.setText(f"Status: {tray_state}")
        self._tray.setToolTip(
            f"INFM — {tray_state} [{hotkey}]" if self._hotkey_registered else f"INFM — {tray_state}"
        )

        self._refresh_stats_ui()
        self._apply_state_icons(state)

    def _apply_state_icons(self, state: MoverState, force: bool = False) -> None:
        hue_deg = (
            (int(time.monotonic() * 60) // 15 * 15) % 360
            if state == MoverState.ACTIVE and self._theme_key == "rainbow"
            else None
        )
        key = (state, self._theme_key, hue_deg)
        if key == self._last_icon_key and not force:
            return
        if hue_deg is not None:
            icon = self._rainbow_icon_cache.get(hue_deg)
            if icon is None:
                icon = make_tray_icon(state, self._theme_key, hue_deg=hue_deg)
                self._rainbow_icon_cache[hue_deg] = icon
        else:
            icon = make_tray_icon(state, self._theme_key)
        self._tray.setIcon(icon)
        self.setWindowIcon(icon)
        app = QApplication.instance()
        if app is not None:
            app.setWindowIcon(icon)
        _, _, desc = TASKBAR_BADGE_COLORS[state]
        hicon = int(make_taskbar_overlay_image(state, theme_key=self._theme_key, hue_deg=hue_deg).toHICON())
        self._taskbar_overlay.set_overlay_icon(self._hwnd, hicon, desc)
        self._last_icon_key = key

    def on_taskbar_created(self) -> None:
        """Re-apply tray and taskbar icons when Explorer creates/rebuilds the taskbar."""
        if not self._tray.isVisible():
            self._tray.show()
        self._apply_state_icons(self._tracker.state, force=True)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().showEvent(event)
        self._apply_state_icons(self._tracker.state, force=True)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        if self._quitting:
            event.accept()
            return
        event.ignore()
        self.hide()
        if not self._tray_notified:
            self._tray_notified = True
            hint = (
                f"Press {self._current_hotkey_label()} anytime to pause or resume."
                if self._hotkey_registered
                else "Click the tray icon anytime to show or pause."
            )
            self._tray.showMessage(
                "INFM is running in the tray",
                hint,
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )

    def quit_app(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self._download_cancelled = True
        self._abort_motion()
        self._hero_btn._fx_timer.stop()
        self._poll_timer.stop()
        self._update_init_timer.stop()
        self._update_repeat_timer.stop()
        self._stats.end_session()
        if self._stats.dirty:
            self._save_stats()
        if self._update_dialog is not None:
            self._update_dialog.close()
            self._update_dialog = None
        self._sync_keep_awake(False)
        unregister_hotkey(self._hwnd, HOTKEY_ID)
        unregister_session_notification(self._hwnd)
        self._taskbar_overlay.dispose()
        self._tray.hide()
        QApplication.quit()


def _handle_instance_ping(server: QLocalServer, on_show) -> None:
    while server.hasPendingConnections():
        conn = server.nextPendingConnection()
        if conn is not None:
            conn.close()
    on_show()


def _acquire_single_instance(on_show, server_name: str = SINGLE_INSTANCE_KEY) -> QLocalServer | None:
    sock = QLocalSocket()
    sock.connectToServer(server_name)
    if sock.waitForConnected(150):
        sock.write(b"show")
        sock.waitForBytesWritten(150)
        sock.disconnectFromServer()
        return None
    QLocalServer.removeServer(server_name)
    server = QLocalServer()
    if server.listen(server_name):
        server.newConnection.connect(lambda: _handle_instance_ping(server, on_show))
    return server


def main() -> int:
    set_app_user_model_id(APP_USER_MODEL_ID)
    app = QApplication(sys.argv)
    app.setApplicationName("INFM")
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("INFM")
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)

    holder: list[INFMWindow] = []
    server = _acquire_single_instance(lambda: holder[0]._show_window() if holder else None)
    if server is None:
        return 0

    window = INFMWindow()
    holder.append(window)

    hotkey_filter = GlobalHotkeyFilter(
        window.toggle_pause,
        on_session_change=window.on_session_lock_changed,
        on_taskbar_created=window.on_taskbar_created,
        hwnd=window._hwnd,
    )
    app.installNativeEventFilter(hotkey_filter)
    app.aboutToQuit.connect(lambda: (server.close(), window.quit_app()))

    if "--minimized" not in sys.argv[1:] and "--tray" not in sys.argv[1:]:
        window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
