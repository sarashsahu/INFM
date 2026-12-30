"""Natural human-like cursor path generation and smart idle state tracking."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
import json
import math
import random


class MoverState(str, Enum):
    WATCHING = "watching"
    ACTIVE = "active"
    PAUSED = "paused"


def _clamp_point(
    pt: tuple[int, int],
    bounds: tuple[int, int, int, int],
    margin: int,
) -> tuple[int, int]:
    left, top, right, bottom = bounds
    min_x = min(right, left + margin)
    max_x = max(min_x, right - margin)
    min_y = min(bottom, top + margin)
    max_y = max(min_y, bottom - margin)
    return max(min_x, min(max_x, pt[0])), max(min_y, min(max_y, pt[1]))


def pick_natural_target(
    current: tuple[int, int],
    anchor: tuple[int, int],
    bounds: tuple[int, int, int, int],
    max_drift: int = 45,
    margin: int = 24,
    rng: random.Random | None = None,
) -> tuple[int, int]:
    """Pick a target near anchor so motion feels organic without wandering off-screen."""
    r = rng or random
    for _ in range(10):
        angle = r.uniform(0.0, math.tau)
        radius = r.uniform(max(12.0, max_drift * 0.35), float(max_drift))
        cand = (
            round(anchor[0] + math.cos(angle) * radius),
            round(anchor[1] + math.sin(angle) * radius),
        )
        clamped = _clamp_point(cand, bounds, margin)
        if math.hypot(clamped[0] - current[0], clamped[1] - current[1]) >= 10:
            return clamped
    # Fallback if anchor is tight against a clamped edge.
    dx = 18 if current[0] <= anchor[0] else -18
    dy = 12 if current[1] <= anchor[1] else -12
    return _clamp_point((current[0] + dx, current[1] + dy), bounds, margin)


def generate_natural_path(
    start: tuple[int, int],
    target: tuple[int, int],
    steps: int = 18,
    rng: random.Random | None = None,
) -> list[tuple[int, int]]:
    """Generate a smooth ease-in-out cubic Bezier path between start and target."""
    r = rng or random
    steps = max(2, steps)
    dx = target[0] - start[0]
    dy = target[1] - start[1]
    dist = math.hypot(dx, dy)
    if dist < 1:
        return [target]

    # Perpendicular unit vector for subtle wrist arc.
    px, py = -dy / dist, dx / dist
    arc_scale = dist * r.uniform(0.15, 0.35) * r.choice((-1.0, 1.0))

    c1 = (
        start[0] + dx * r.uniform(0.2, 0.4) + px * arc_scale,
        start[1] + dy * r.uniform(0.2, 0.4) + py * arc_scale,
    )
    c2 = (
        start[0] + dx * r.uniform(0.6, 0.8) + px * arc_scale * r.uniform(0.3, 0.9),
        start[1] + dy * r.uniform(0.6, 0.8) + py * arc_scale * r.uniform(0.3, 0.9),
    )

    points: list[tuple[int, int]] = []
    for i in range(1, steps + 1):
        u = i / steps
        t = u * u * (3.0 - 2.0 * u)  # Smoothstep easing
        mt = 1.0 - t
        x = (
            mt**3 * start[0]
            + 3 * mt**2 * t * c1[0]
            + 3 * mt * t**2 * c2[0]
            + t**3 * target[0]
        )
        y = (
            mt**3 * start[1]
            + 3 * mt**2 * t * c1[1]
            + 3 * mt * t**2 * c2[1]
            + t**3 * target[1]
        )
        pt = (round(x), round(y))
        if not points or pt != points[-1]:
            points.append(pt)
    if points[-1] != target:
        points.append(target)
    return points


def generate_circle_path(
    start: tuple[int, int],
    radius: int = 28,
    bounds: tuple[int, int, int, int] | None = None,
    margin: int = 8,
    steps: int = 28,
    rng: random.Random | None = None,
) -> list[tuple[int, int]]:
    """Generate a smooth ease-in-out circular path starting and ending at start."""
    r = rng or random
    rad = max(4, int(radius))
    steps = max(8, int(steps))
    base_angle = r.uniform(0.0, math.tau)
    direction = r.choice((-1.0, 1.0))

    angle = base_angle
    if bounds is not None:
        left, top, right, bottom = bounds
        min_x = min(right, left + margin)
        max_x = max(min_x, right - margin)
        min_y = min(bottom, top + margin)
        max_y = max(min_y, bottom - margin)
        for k in range(12):
            cand = base_angle + (k / 12.0) * math.tau
            cx = start[0] + math.cos(cand) * rad
            cy = start[1] + math.sin(cand) * rad
            if (min_x + rad <= cx <= max_x - rad) and (min_y + rad <= cy <= max_y - rad):
                angle = cand
                break
        else:
            mid_x = (left + right) / 2.0
            mid_y = (top + bottom) / 2.0
            angle = math.atan2(mid_y - start[1], mid_x - start[0])

    cx = start[0] + math.cos(angle) * rad
    cy = start[1] + math.sin(angle) * rad
    start_angle = angle + math.pi

    points: list[tuple[int, int]] = []
    for i in range(1, steps + 1):
        u = i / steps
        t = u * u * (3.0 - 2.0 * u)  # Smoothstep easing
        theta = start_angle + direction * t * math.tau
        pt = (round(cx + math.cos(theta) * rad), round(cy + math.sin(theta) * rad))
        if bounds is not None and i < steps:
            pt = _clamp_point(pt, bounds, margin)
        if not points or pt != points[-1]:
            points.append(pt)
    if not points or points[-1] != start:
        points.append(start)
    return points


def next_interval_ms(base_interval_s: float, rng: random.Random | None = None) -> int:
    """Return a jittered delay in ms around base_interval_s to avoid robotic timing."""
    r = rng or random
    jittered = base_interval_s * r.uniform(0.65, 1.35)
    return max(1000, round(jittered * 1000))


@dataclass
class IdleStateTracker:
    """Coordinates smart idle detection, user-takeover detection, and pause state."""

    state: MoverState = MoverState.WATCHING
    anchor: tuple[int, int] | None = None
    last_known_pos: tuple[int, int] = (0, 0)
    last_self_input_tick: int = 0
    last_self_move_end_ms: int = -10_000
    next_move_at_ms: int = 0
    moves_done: int = 0
    manual_mode: bool = False

    def _activate(self, now_ms: int, cursor_pos: tuple[int, int], input_tick: int) -> None:
        self.state = MoverState.ACTIVE
        self.anchor = cursor_pos
        self.last_known_pos = cursor_pos
        self.last_self_input_tick = input_tick
        self.next_move_at_ms = now_ms

    def set_manual_mode(self, manual: bool) -> MoverState:
        self.manual_mode = manual
        if manual and self.state == MoverState.WATCHING:
            self.state = MoverState.PAUSED
            self.anchor = None
        elif not manual and self.state == MoverState.PAUSED:
            self.state = MoverState.WATCHING
            self.anchor = None
        return self.state

    def toggle_pause(
        self,
        now_ms: int = 0,
        cursor_pos: tuple[int, int] = (0, 0),
        input_tick: int = 0,
    ) -> MoverState:
        if self.manual_mode:
            if self.state == MoverState.ACTIVE:
                self.state = MoverState.PAUSED
                self.anchor = None
            else:
                self._activate(now_ms, cursor_pos, input_tick)
            return self.state

        if self.state == MoverState.PAUSED:
            self.state = MoverState.WATCHING
            self.anchor = None
        else:
            self.state = MoverState.PAUSED
            self.anchor = None
        return self.state

    def note_self_move_finished(
        self,
        now_ms: int,
        cursor_pos: tuple[int, int],
        input_tick: int,
        base_interval_s: float,
        rng: random.Random | None = None,
    ) -> None:
        self.last_known_pos = cursor_pos
        self.last_self_input_tick = input_tick
        self.last_self_move_end_ms = now_ms
        self.next_move_at_ms = now_ms + next_interval_ms(base_interval_s, rng)
        self.moves_done += 1

    def cancel_active_to_watching(self) -> None:
        if self.state == MoverState.ACTIVE:
            self.state = MoverState.PAUSED if self.manual_mode else MoverState.WATCHING
            self.anchor = None

    def evaluate(
        self,
        now_ms: int,
        idle_ms: int,
        input_tick: int,
        cursor_pos: tuple[int, int],
        idle_threshold_s: float,
    ) -> bool:
        """Update state from OS idle signals; return True when a natural move should start."""
        if self.state == MoverState.PAUSED:
            return False

        if self.manual_mode:
            if self.state != MoverState.ACTIVE:
                self.state = MoverState.PAUSED
                self.anchor = None
                return False
            if (
                abs(cursor_pos[0] - self.last_known_pos[0]) > 3
                or abs(cursor_pos[1] - self.last_known_pos[1]) > 3
            ):
                self.anchor = cursor_pos
                self.last_known_pos = cursor_pos
            self.last_self_input_tick = input_tick
            return now_ms >= self.next_move_at_ms

        threshold_ms = max(0, round(idle_threshold_s * 1000))

        if self.state == MoverState.WATCHING:
            if idle_ms >= threshold_ms:
                self._activate(now_ms, cursor_pos, input_tick)
                return True
            return False

        # ACTIVE: detect if user moved the mouse or pressed a key.
        cursor_moved = (
            abs(cursor_pos[0] - self.last_known_pos[0]) > 3
            or abs(cursor_pos[1] - self.last_known_pos[1]) > 3
        )
        if cursor_moved:
            self.cancel_active_to_watching()
            return False

        if input_tick != self.last_self_input_tick:
            # Allow 150ms grace right after SendInput for Windows tick latching.
            if now_ms - self.last_self_move_end_ms <= 150:
                self.last_self_input_tick = input_tick
            else:
                self.cancel_active_to_watching()
                return False

        return now_ms >= self.next_move_at_ms


STATS_RETENTION_DAYS = 90
_WEEKDAY_LETTERS = "MTWTFSS"
_STATS_RANKS = (
    (300, "Quick Escape"),
    (1200, "Snack Bandit"),
    (3600, "Coffee Ninja"),
    (10800, "Green-Dot Ghost"),
    (28800, "HR's Blind Spot"),
    (72000, "Professional Phantom"),
)


def format_duration(seconds: int) -> str:
    """Format seconds into a compact human-readable duration (e.g. 42s, 4m 05s, 2h 10m)."""
    total = max(0, int(seconds))
    if total < 60:
        return f"{total}s"
    if total < 3600:
        mins, secs = divmod(total, 60)
        return f"{mins}m {secs:02d}s" if secs else f"{mins}m"
    hours, rem = divmod(total, 3600)
    mins = rem // 60
    return f"{hours}h {mins:02d}m" if mins else f"{hours}h"


def get_stats_rank(saves: int, saved_s: int) -> str:
    if saves <= 0:
        return "Desk Prisoner"
    for limit_s, title in _STATS_RANKS:
        if saved_s < limit_s:
            return title
    return "Mythical Employee"


def get_stats_receipt(saved_s: int, pings: int, streak: int) -> str:
    if saved_s <= 0:
        return "0 coffees · 0 fake alibis · untouched"
    if saved_s < 1200:
        base = f"≈ {saved_s // 30} reels · {pings} fake nudges"
    elif saved_s < 7200:
        base = f"≈ {saved_s / 240:.1f} coffees · {saved_s / 1200:.1f} power naps"
    else:
        base = f"≈ {saved_s / 1320:.1f} sitcom eps · {saved_s / 240:.0f} coffees"
    return f"{base} · {streak}d streak" if streak >= 2 else base


@dataclass
class StatsTracker:
    """Tracks daily away saves, active cover time, pings, and longest escape."""

    # YYYY-MM-DD -> [saves, saved_ms, pings, longest_ms]
    days: dict[str, list[int]] = field(default_factory=dict)
    _session_counted: bool = False
    _session_ms: int = 0
    dirty: bool = False

    def _bucket(self, day_key: str) -> list[int]:
        return self.days.setdefault(day_key, [0, 0, 0, 0])

    def prune(self, today: date | None = None) -> None:
        cutoff = ((today or date.today()) - timedelta(days=STATS_RETENTION_DAYS - 1)).isoformat()
        stale = [k for k in self.days if k < cutoff]
        for key in stale:
            del self.days[key]
        if stale:
            self.dirty = True

    def load(self, raw: str, today: date | None = None) -> None:
        self.days = {}
        self.end_session()
        self.dirty = False
        if not raw:
            return
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return
        if not isinstance(data, dict):
            return
        for key, val in data.items():
            try:
                date.fromisoformat(key)
            except (TypeError, ValueError):
                continue
            if (
                isinstance(val, list)
                and len(val) == 4
                and all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in val)
            ):
                self.days[key] = list(val)
        self.prune(today)

    def dump(self) -> str:
        self.dirty = False
        return json.dumps(self.days, separators=(",", ":"), sort_keys=True)

    def record_action(self, day_key: str) -> None:
        bucket = self._bucket(day_key)
        if not self._session_counted:
            bucket[0] += 1
            self._session_counted = True
            self._session_ms = 0
        bucket[2] += 1
        self.dirty = True

    def tick(self, day_key: str, dt_ms: int, active: bool) -> None:
        if not active:
            self.end_session()
            return
        if not self._session_counted:
            return
        # Cap step so sleep/hibernate gaps never fabricate hours of saved time.
        step = max(0, min(10_000, int(dt_ms)))
        if step == 0:
            return
        bucket = self._bucket(day_key)
        bucket[1] += step
        self._session_ms += step
        if self._session_ms > bucket[3]:
            bucket[3] = self._session_ms
        self.dirty = True

    def end_session(self) -> None:
        self._session_counted = False
        self._session_ms = 0

    def summary(self, range_key: str = "day", today: date | None = None) -> dict[str, object]:
        ref = today or date.today()
        norm_key = range_key if range_key in ("day", "week", "month") else "day"
        span = {"day": 1, "week": 7, "month": 30}[norm_key]

        saves = 0
        saved_ms = 0
        pings = 0
        longest_ms = 0
        for i in range(span):
            bucket = self.days.get((ref - timedelta(days=i)).isoformat())
            if bucket is None:
                continue
            saves += bucket[0]
            saved_ms += bucket[1]
            pings += bucket[2]
            if bucket[3] > longest_ms:
                longest_ms = bucket[3]

        streak = 0
        cursor = ref if self.days.get(ref.isoformat(), [0])[0] > 0 else ref - timedelta(days=1)
        while self.days.get(cursor.isoformat(), [0])[0] > 0:
            streak += 1
            cursor -= timedelta(days=1)

        bar_days = 30 if norm_key == "month" else 7
        bars: list[tuple[str, float]] = []
        for i in range(bar_days - 1, -1, -1):
            d = ref - timedelta(days=i)
            bucket = self.days.get(d.isoformat())
            label = _WEEKDAY_LETTERS[d.weekday()] if bar_days == 7 else ""
            bars.append((label, (bucket[1] / 1000.0) if bucket is not None else 0.0))

        saved_s = saved_ms // 1000
        longest_s = longest_ms // 1000
        if saves <= 0:
            headline = {
                "day": "No escapes today. Did you actually work?",
                "week": "Zero escapes in 7 days. Blink twice for help.",
                "month": "Zero escapes in 30 days. Absolute machine.",
            }[norm_key]
        else:
            times = "once" if saves == 1 else f"{saves} times"
            period = {"day": "today", "week": "this week", "month": "this month"}[norm_key]
            headline = f"You dipped {times} {period} — saved your ass for {format_duration(saved_s)}."

        return {
            "range": norm_key,
            "saves": saves,
            "saved_s": saved_s,
            "pings": pings,
            "longest_s": longest_s,
            "streak": streak,
            "bars": bars,
            "rank": get_stats_rank(saves, saved_s),
            "headline": headline,
            "receipt": get_stats_receipt(saved_s, pings, streak),
        }
