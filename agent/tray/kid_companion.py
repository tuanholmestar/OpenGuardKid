"""Sunny Storybook Kid Companion Desktop GUI & Always-On-Top Popup System for Windows Agent.

Runs a dedicated Tkinter mainloop daemon thread that processes all UI state updates,
lock/pause overlays, and floating bottom-right notification cards via a thread-safe
`queue.Queue` polled with `root.after(150, ...)` — zero cross-thread Tkinter calls.
Remains 100% safe and non-blocking in headless / pytest environments.
"""

from __future__ import annotations

import asyncio
import gc
import inspect
import os
import queue
import re
import socket
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from agent.config import load_child_id
from agent.core.http_client import HTTPClient
from agent.core.logging import get_logger
from agent.service.pairing import PairingResult, verify_pairing_code
from agent.tray.tray_app import (
    PRIVACY_SUMMARY_TEXT,
    TrayStatusSnapshot,
    validate_request_reason,
)

logger = get_logger("kid_companion")


# ---------------------------------------------------------------------------
# Sunny Storybook Theme Palette
# ---------------------------------------------------------------------------

SUNNY_THEME: Dict[str, str] = {
    "bg_cream": "#FFFDF7",
    "card_white": "#FFFFFF",
    "card_warm": "#FFFBEB",
    "card_lavender": "#FAF5FF",
    "card_coral": "#FFF1F2",
    "border_gold": "#FDE68A",
    "border_sky": "#BAE6FD",
    "border_lavender": "#DDD6FE",
    "border_coral": "#FECDD3",
    "border_mint": "#A7F3D0",
    "text_navy": "#1E293B",
    "text_slate": "#475569",
    "text_subtle": "#64748B",
    # Status pills
    "pill_active_bg": "#DCFCE7",
    "pill_active_fg": "#166534",
    "pill_active_border": "#86EFAC",
    "pill_paused_bg": "#E0E7FF",
    "pill_paused_fg": "#3730A3",
    "pill_paused_border": "#A5B4FC",
    "pill_locked_bg": "#F3E8FF",
    "pill_locked_fg": "#6B21A8",
    "pill_locked_border": "#D8B4FE",
    "pill_setup_bg": "#FEF3C7",
    "pill_setup_fg": "#92400E",
    "pill_setup_border": "#FDE68A",
    # Progress bar
    "bar_track": "#F1F5F9",
    "bar_good": "#22C55E",
    "bar_mid": "#F59E0B",
    "bar_low": "#FB7185",
    "bar_idle": "#38BDF8",
}

EXTRA_TIME_CHIPS: Tuple[str, ...] = (
    "Con cần làm nốt bài tập ạ!",
    "Con đang xem bài giảng trên lớp ạ!",
    "Cho con thêm 15 phút nhé Bố/Mẹ!",
)

FALSE_POSITIVE_CHIPS: Tuple[str, ...] = (
    "Đây là trang học tập ở trường ạ!",
    "Con cần dùng để tra cứu bài học ạ!",
    "Trang này an toàn, nhờ Bố/Mẹ mở giúp con!",
)

DEFAULT_WELCOME_NOTICE = "Chúc bé một ngày học tập vui vẻ và sáng tạo nhé!"
DEFAULT_LOCK_MESSAGE = "Mắt bé cần nghỉ ngơi một chút nha!"
UNLOCK_CELEBRATION_MESSAGE = "🎉 Bố/Mẹ đã mở khóa máy rồi! Chúc bé học vui nhé!"

POPUP_DEDUP_SECONDS: float = 15.0
POPUP_AUTO_DISMISS_MS: int = 9000
QUEUE_POLL_MS: int = 150
STATUS_REFRESH_MS: int = 1500


@dataclass(frozen=True)
class PopupRecord:
    """Inspectable record of a popup/notice triggered on KidCompanionUI."""

    category: str
    title: str
    message: str
    mood: str
    target: str = ""


# ---------------------------------------------------------------------------
# Pure Testable Helpers
# ---------------------------------------------------------------------------


def detect_lock_transition(
    prev_snapshot: Optional[TrayStatusSnapshot],
    curr_snapshot: Optional[TrayStatusSnapshot],
) -> Optional[str]:
    """Detect lock / pause / unlock transitions between two status snapshots.

    Returns:
      - `'locked'` when `is_locked` transitions `False -> True` (or starts locked)
      - `'paused'` when `paused_until` transitions `None -> active` while unlocked
      - `'unlocked'` when returning from locked or paused to normal active state
      - `None` when in steady state
    """
    if curr_snapshot is None:
        return None

    curr_locked = bool(curr_snapshot.is_locked)
    curr_paused = curr_snapshot.paused_until is not None

    if prev_snapshot is None:
        if curr_locked:
            return "locked"
        if curr_paused:
            return "paused"
        return None

    prev_locked = bool(prev_snapshot.is_locked)
    prev_paused = prev_snapshot.paused_until is not None

    if not prev_locked and curr_locked:
        return "locked"

    if not curr_locked and curr_paused and (not prev_paused or prev_locked):
        return "paused"

    if (prev_locked or prev_paused) and (not curr_locked and not curr_paused):
        return "unlocked"

    return None


def format_status_pill(snapshot: TrayStatusSnapshot) -> Tuple[str, str, str, str]:
    """Return `(text, bg_color, fg_color, border_color)` for the live status pill."""
    if snapshot.is_locked:
        return (
            "🔒 Máy đang tạm khóa bởi Bố/Mẹ",
            SUNNY_THEME["pill_locked_bg"],
            SUNNY_THEME["pill_locked_fg"],
            SUNNY_THEME["pill_locked_border"],
        )
    if snapshot.paused_until is not None:
        hhmm = _format_hhmm(snapshot.paused_until)
        return (
            f"🌙 Đang tạm nghỉ đến {hhmm}",
            SUNNY_THEME["pill_paused_bg"],
            SUNNY_THEME["pill_paused_fg"],
            SUNNY_THEME["pill_paused_border"],
        )
    if not snapshot.paired and snapshot.quota_minutes <= 0:
        return (
            "✨ Guardy đang sẵn sàng đồng hành",
            SUNNY_THEME["pill_setup_bg"],
            SUNNY_THEME["pill_setup_fg"],
            SUNNY_THEME["pill_setup_border"],
        )
    return (
        "🟢 Đang hoạt động vui vẻ",
        SUNNY_THEME["pill_active_bg"],
        SUNNY_THEME["pill_active_fg"],
        SUNNY_THEME["pill_active_border"],
    )


def format_remaining_time_heading(snapshot: TrayStatusSnapshot) -> Tuple[str, str, float, str]:
    """Return `(headline, caption, ratio_0_to_1, bar_color)` for the Screen Time card."""
    if snapshot.quota_minutes > 0:
        rem = max(0, int(snapshot.remaining_minutes))
        quota = max(1, int(snapshot.quota_minutes))
        used = max(0, int(snapshot.used_minutes))
        ratio = max(0.0, min(1.0, rem / float(quota)))
        if rem <= 5:
            color = SUNNY_THEME["bar_low"]
        elif rem <= 15 or ratio <= 0.25:
            color = SUNNY_THEME["bar_mid"]
        else:
            color = SUNNY_THEME["bar_good"]
        headline = f"Còn {rem} / {quota} phút hôm nay"
        caption = f"Đã dùng {used} phút • Nhớ chớp mắt và ngồi thẳng lưng nhé!"
        return headline, caption, ratio, color

    used = max(0, int(snapshot.used_minutes))
    headline = "Đang theo dõi thời gian học & chơi"
    caption = (
        f"Hôm nay bé đã dùng {used} phút • Nhớ nghỉ mắt sau mỗi 30 phút nha!"
        if used > 0
        else "Chúc bé học tập thật tập trung và vui vẻ!"
    )
    return headline, caption, 1.0, SUNNY_THEME["bar_idle"]


def _format_hhmm(dt: datetime) -> str:
    try:
        if dt.tzinfo is not None:
            return dt.astimezone().strftime("%H:%M")
        return dt.strftime("%H:%M")
    except Exception:
        return "--:--"


PAIRING_CODE_PLACEHOLDER = "VD: A1B2C3D4"


def normalize_pairing_code(raw: str) -> Tuple[bool, str, Optional[str]]:
    """Strip whitespace/dashes, uppercase, and validate an 8-char [A-Z0-9] pairing code.

    Returns `(is_valid, normalized_code, error_message_or_none)`.
    """
    cleaned = re.sub(r"[\s\-–—]+", "", str(raw or "")).upper()
    if not cleaned:
        return False, "", "Vui lòng nhập mã ghép nối gồm 8 ký tự."
    if not re.fullmatch(r"[A-Z0-9]+", cleaned):
        return False, cleaned, "Mã ghép nối chỉ gồm chữ cái (A-Z) và chữ số (0-9)."
    if len(cleaned) != 8:
        return (
            False,
            cleaned,
            "Mã ghép nối phải có đúng 8 ký tự (VD: A1B2C3D4).",
        )
    return True, cleaned, None


def format_pairing_error_message(result: Any) -> str:
    """Map a failed `PairingResult` to a warm, parent-friendly Vietnamese explanation."""
    code = getattr(result, "error_code", None)
    raw_err = str(getattr(result, "error", "") or "").strip()

    if code == 404:
        return "Không tìm thấy hồ sơ Bé (Child ID). Hãy mở Cài đặt nâng cao để kiểm tra lại nhé!"
    if code == 410:
        return "Mã ghép nối đã hết hạn (quá 10 phút). Bố/Mẹ hãy tạo mã mới trên Bảng điều khiển nhé!"
    if code == 422:
        return "Mã ghép nối không đúng hoặc đã được sử dụng. Vui lòng kiểm tra lại!"
    if code in (408, 503):
        return "Không kết nối được máy chủ. Vui lòng kiểm tra mạng hoặc Backend URL trong Cài đặt nâng cao!"
    if code == 409:
        return "Thiết bị đã ghép nối trước đó. Hãy dùng 'Ghép lại thiết bị' để đổi mã mới."
    if raw_err:
        return f"Chưa thể ghép nối: {raw_err}"
    return "Chưa thể ghép nối thiết bị. Vui lòng kiểm tra lại mã và thử lại nhé!"


# ---------------------------------------------------------------------------
# Guardy Mascot Vector Renderer (Tkinter Canvas)
# ---------------------------------------------------------------------------


def draw_guardy(canvas: Any, mood: str = "happy") -> str:
    """Draw the Guardy shield-bear mascot on a Tkinter Canvas for the given mood.

    Supported moods: `'happy'`, `'sleepy'`, `'locked'`, `'alert'`, `'celebrate'`.
    Returns the normalized mood rendered.
    """
    normalized = mood if mood in ("happy", "sleepy", "locked", "alert", "celebrate") else "happy"
    canvas.delete("all")

    try:
        w = int(float(canvas.cget("width")))
        h = int(float(canvas.cget("height")))
    except Exception:
        w, h = 88, 88

    cx = w / 2.0
    cy = h / 2.0
    s = min(w, h) / 100.0

    palettes = {
        "happy": {
            "halo": "#E0F2FE",
            "body": "#38BDF8",
            "rim": "#0284C7",
            "ear_inner": "#FDE68A",
            "cheek": "#FDA4AF",
        },
        "sleepy": {
            "halo": "#E0E7FF",
            "body": "#6366F1",
            "rim": "#4338CA",
            "ear_inner": "#C7D2FE",
            "cheek": "#F9A8D4",
        },
        "locked": {
            "halo": "#F3E8FF",
            "body": "#8B5CF6",
            "rim": "#6D28D9",
            "ear_inner": "#DDD6FE",
            "cheek": "#F9A8D4",
        },
        "alert": {
            "halo": "#FFE4E6",
            "body": "#FB7185",
            "rim": "#E11D48",
            "ear_inner": "#FECDD3",
            "cheek": "#FDE047",
        },
        "celebrate": {
            "halo": "#FEF3C7",
            "body": "#F59E0B",
            "rim": "#D97706",
            "ear_inner": "#FEF08A",
            "cheek": "#FDA4AF",
        },
    }
    pal = palettes[normalized]

    # 1. Soft pastel halo circle
    canvas.create_oval(
        cx - 44 * s,
        cy - 44 * s,
        cx + 44 * s,
        cy + 44 * s,
        fill=pal["halo"],
        outline="",
    )

    # 2. Cute bear ears peeking above the shield
    for sign in (-1, 1):
        ex = cx + sign * 24 * s
        ey = cy - 24 * s
        canvas.create_oval(
            ex - 11 * s,
            ey - 11 * s,
            ex + 11 * s,
            ey + 11 * s,
            fill=pal["body"],
            outline=pal["rim"],
            width=max(1, int(2 * s)),
        )
        canvas.create_oval(
            ex - 6 * s,
            ey - 6 * s,
            ex + 6 * s,
            ey + 6 * s,
            fill=pal["ear_inner"],
            outline="",
        )

    # 3. Rounded shield-bear head/body
    shield_pts = [
        cx,
        cy - 30 * s,
        cx + 28 * s,
        cy - 20 * s,
        cx + 26 * s,
        cy + 10 * s,
        cx,
        cy + 34 * s,
        cx - 26 * s,
        cy + 10 * s,
        cx - 28 * s,
        cy - 20 * s,
    ]
    canvas.create_polygon(
        shield_pts,
        smooth=True,
        fill=pal["body"],
        outline=pal["rim"],
        width=max(2, int(2.5 * s)),
    )

    # 4. Warm cream muzzle / snout
    canvas.create_oval(
        cx - 13 * s,
        cy - 3 * s,
        cx + 13 * s,
        cy + 15 * s,
        fill="#FFFDF7",
        outline="",
    )

    # 5. Rosy cheeks
    for sign in (-1, 1):
         canvas.create_oval(
            cx + sign * 17 * s - 5 * s,
            cy + 1 * s,
            cx + sign * 17 * s + 5 * s,
            cy + 8 * s,
            fill=pal["cheek"],
            outline="",
        )

    # 6. Little bear nose
    canvas.create_oval(
        cx - 4.5 * s,
        cy - 0.5 * s,
        cx + 4.5 * s,
        cy + 5.5 * s,
        fill="#1E293B",
        outline="",
    )

    # 7. Mood-specific eyes & mouth
    if normalized == "sleepy":
        for sign in (-1, 1):
            ex = cx + sign * 12 * s
            canvas.create_arc(
                ex - 5.5 * s,
                cy - 13 * s,
                ex + 5.5 * s,
                cy - 4 * s,
                start=200,
                extent=140,
                style="arc",
                outline="#1E293B",
                width=max(2, int(2 * s)),
            )
        canvas.create_oval(
            cx - 2.5 * s,
            cy + 7.5 * s,
            cx + 2.5 * s,
            cy + 12 * s,
            fill="#1E293B",
            outline="",
        )
    elif normalized == "celebrate":
        for sign in (-1, 1):
            ex = cx + sign * 12 * s
            canvas.create_arc(
                ex - 5.5 * s,
                cy - 13 * s,
                ex + 5.5 * s,
                cy - 3 * s,
                start=20,
                extent=140,
                style="arc",
                outline="#1E293B",
                width=max(2, int(2.2 * s)),
            )
        canvas.create_arc(
            cx - 7 * s,
            cy + 4 * s,
            cx + 7 * s,
            cy + 13 * s,
            start=200,
            extent=140,
            style="arc",
            outline="#1E293B",
            width=max(2, int(2 * s)),
        )
    elif normalized == "alert":
        for sign in (-1, 1):
            ex = cx + sign * 12 * s
            canvas.create_oval(
                ex - 4.5 * s,
                cy - 13 * s,
                ex + 4.5 * s,
                cy - 4 * s,
                fill="#1E293B",
                outline="",
            )
            canvas.create_oval(
                ex - 2 * s,
                cy - 11.5 * s,
                ex + 0.8 * s,
                cy - 8.5 * s,
                fill="#FFFFFF",
                outline="",
            )
        canvas.create_oval(
            cx - 3 * s,
            cy + 7.5 * s,
            cx + 3 * s,
            cy + 12.5 * s,
            outline="#1E293B",
            width=max(1, int(1.8 * s)),
        )
    else:
        # 'happy' and 'locked' — calm friendly eyes + warm smile
        for sign in (-1, 1):
            ex = cx + sign * 12 * s
            canvas.create_oval(
                ex - 4 * s,
                cy - 12 * s,
                ex + 4 * s,
                cy - 4 * s,
                fill="#1E293B",
                outline="",
            )
            canvas.create_oval(
                ex - 2 * s,
                cy - 10.5 * s,
                ex + 0.5 * s,
                cy - 8 * s,
                fill="#FFFFFF",
                outline="",
            )
        canvas.create_arc(
            cx - 6.5 * s,
            cy + 4 * s,
            cx + 6.5 * s,
            cy + 12.5 * s,
            start=200,
            extent=140,
            style="arc",
            outline="#1E293B",
            width=max(2, int(2 * s)),
        )

    # 8. Mood accessories!
    if normalized == "happy":
        # Gold star badge on bottom-right
        _draw_star(canvas, cx + 26 * s, cy + 25 * s, 10 * s, "#FACC15", "#CA8A04")
    elif normalized == "sleepy":
        # Crescent moon + floating Zzz
        mx, my = cx + 27 * s, cy - 26 * s
        canvas.create_oval(
            mx - 8 * s,
            my - 8 * s,
            mx + 8 * s,
            my + 8 * s,
            fill="#FACC15",
            outline="",
        )
        canvas.create_oval(
            mx - 3 * s,
            my - 10 * s,
            mx + 10 * s,
            my + 4 * s,
            fill=pal["halo"],
            outline="",
        )
        canvas.create_text(
            cx + 28 * s,
            cy + 20 * s,
            text="Zzz",
            fill="#4338CA",
            font=("Segoe UI", max(8, int(10 * s)), "bold"),
        )
    elif normalized == "locked":
        # Cozy golden padlock badge
        lx, ly = cx + 25 * s, cy + 24 * s
        canvas.create_arc(
            lx - 6 * s,
            ly - 13 * s,
            lx + 6 * s,
            ly - 1 * s,
            start=0,
            extent=180,
            style="arc",
            outline="#B45309",
            width=max(2, int(2.4 * s)),
        )
        canvas.create_rectangle(
            lx - 9 * s,
            ly - 7 * s,
            lx + 9 * s,
            ly + 8 * s,
            fill="#FBBF24",
            outline="#B45309",
            width=max(1, int(1.6 * s)),
        )
        canvas.create_oval(
            lx - 2 * s,
            ly - 2 * s,
            lx + 2 * s,
            ly + 3 * s,
            fill="#78350F",
            outline="",
        )
    elif normalized == "alert":
        # Mini golden shield + checkmark emblem
        ax, ay = cx + 26 * s, cy + 24 * s
        canvas.create_oval(
            ax - 10 * s,
            ay - 10 * s,
            ax + 10 * s,
            ay + 10 * s,
            fill="#FEF08A",
            outline="#CA8A04",
            width=max(1, int(1.8 * s)),
        )
        canvas.create_line(
            ax - 4.5 * s,
            ay + 0.5 * s,
            ax - 1 * s,
            ay + 4.5 * s,
            ax + 5.5 * s,
            ay - 3.5 * s,
            fill="#B45309",
            width=max(2, int(2.4 * s)),
        )
    elif normalized == "celebrate":
        # Cute golden crown on top + sparkles
        crown_pts = [
            cx - 13 * s,
            cy - 31 * s,
            cx - 15 * s,
            cy - 43 * s,
            cx - 6 * s,
            cy - 36 * s,
            cx,
            cy - 45 * s,
            cx + 6 * s,
            cy - 36 * s,
            cx + 15 * s,
            cy - 43 * s,
            cx + 13 * s,
            cy - 31 * s,
        ]
        canvas.create_polygon(
            crown_pts,
            fill="#FDE047",
            outline="#B45309",
            width=max(1, int(1.6 * s)),
        )
        canvas.create_text(
            cx - 31 * s,
            cy + 20 * s,
            text="✦",
            fill="#D97706",
            font=("Segoe UI", max(8, int(11 * s)), "bold"),
        )
        canvas.create_text(
            cx + 31 * s,
            cy + 20 * s,
            text="✦",
            fill="#D97706",
            font=("Segoe UI", max(8, int(11 * s)), "bold"),
        )

    return normalized


def _draw_star(
    canvas: Any,
    cx: float,
    cy: float,
    radius: float,
    fill: str,
    outline: str,
) -> None:
    import math

    pts: List[float] = []
    inner = radius * 0.45
    for i in range(10):
        angle = math.radians(-90 + i * 36)
        r = radius if i % 2 == 0 else inner
        pts.append(cx + r * math.cos(angle))
        pts.append(cy + r * math.sin(angle))
    canvas.create_polygon(pts, fill=fill, outline=outline, width=1)


# ---------------------------------------------------------------------------
# KidCompanionUI Controller
# ---------------------------------------------------------------------------


class KidCompanionUI:
    """Child-friendly desktop window & always-on-top popup controller for OpenGuard Kids."""

    def __init__(
        self,
        *,
        status_provider: Callable[[], TrayStatusSnapshot],
        on_request_extra_time: Optional[Callable[[str, str], None]] = None,
        on_report_false_positive: Optional[Callable[[str, str], None]] = None,
        headless: Optional[bool] = None,
        dedup_seconds: float = POPUP_DEDUP_SECONDS,
        auto_show_on_start: bool = True,
    ) -> None:
        self.status_provider = status_provider
        self.on_request_extra_time = on_request_extra_time
        self.on_report_false_positive = on_report_false_positive
        self.headless: bool = (
            headless if headless is not None else bool(os.getenv("PYTEST_CURRENT_TEST"))
        )
        self.dedup_seconds: float = float(dedup_seconds)
        self.auto_show_on_start: bool = auto_show_on_start

        self._ui_queue: "queue.Queue[Tuple[str, Tuple[Any, ...]]]" = queue.Queue()
        self._dedup_lock = threading.Lock()
        self._popup_dedup: Dict[str, float] = {}

        self._running: bool = False
        self._main_window_visible: bool = False
        self._overlay_mode: Optional[str] = None
        self._latest_notice: str = DEFAULT_WELCOME_NOTICE
        self._prev_snapshot: Optional[TrayStatusSnapshot] = None
        self.popup_events: List[PopupRecord] = []

        # Tkinter thread & widget handles (owned EXCLUSIVELY by _tk_thread)
        self._thread: Optional[threading.Thread] = None
        self._ready_event = threading.Event()
        self._root: Any = None
        self._mascot_canvas: Any = None
        self._current_mascot_mood: str = "happy"
        self._pill_outer: Any = None
        self._pill_label: Any = None
        self._connection_label: Any = None
        self._time_headline_label: Any = None
        self._time_caption_label: Any = None
        self._progress_canvas: Any = None
        self._notice_label: Any = None

        self._overlay_win: Any = None
        self._overlay_mascot_canvas: Any = None
        self._overlay_heading_label: Any = None
        self._overlay_msg_label: Any = None
        self._active_toasts: List[Any] = []
        self._active_dialog: Any = None
        self._pairing_wizard_win: Any = None
        self._pairing_wizard_done_event: Optional[threading.Event] = None

    # ------------------------------------------------------------------
    # Inspectable properties
    # ------------------------------------------------------------------

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_main_window_visible(self) -> bool:
        return self._main_window_visible

    @property
    def overlay_mode(self) -> Optional[str]:
        return self._overlay_mode

    @property
    def latest_notice(self) -> str:
        return self._latest_notice

    # ------------------------------------------------------------------
    # Pure / Testable Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def detect_lock_transition(
        prev_snapshot: Optional[TrayStatusSnapshot],
        curr_snapshot: Optional[TrayStatusSnapshot],
    ) -> Optional[str]:
        """Delegate to pure lock/pause/unlock transition detector."""
        return detect_lock_transition(prev_snapshot, curr_snapshot)

    def should_show_popup(self, key: str, now: Optional[float] = None) -> bool:
        """Return True if `key` has not been shown within `self.dedup_seconds`."""
        normalized_key = (key or "").strip().lower()
        ts = time.monotonic() if now is None else float(now)
        with self._dedup_lock:
            last_ts = self._popup_dedup.get(normalized_key)
            if last_ts is not None and (ts - last_ts) < self.dedup_seconds:
                return False
            self._popup_dedup[normalized_key] = ts
            # Prune expired keys to bound memory over multi-day uptime
            cutoff = ts - max(60.0, self.dedup_seconds * 4.0)
            stale = [k for k, v in self._popup_dedup.items() if v < cutoff]
            for k in stale:
                self._popup_dedup.pop(k, None)
            return True

    # ------------------------------------------------------------------
    # Public Lifecycle & Thread-Safe Commands
    # ------------------------------------------------------------------

    def start(self) -> bool:
        """Start the Kid Companion UI (spawns dedicated daemon thread unless headless)."""
        if self._running:
            return True

        self._running = True
        if self.headless:
            self._main_window_visible = self.auto_show_on_start
            self.refresh_status_once()
            logger.info("KidCompanionUI started in headless mode")
            return True

        self._ready_event.clear()
        self._thread = threading.Thread(
            target=self._tk_thread_main,
            name="KidCompanionUIThread",
            daemon=True,
        )
        self._thread.start()
        self._ready_event.wait(timeout=2.0)
        return self._running

    def stop(self) -> None:
        """Stop the Kid Companion UI cleanly without terminating the Agent process."""
        if not self._running:
            return
        self._running = False
        self._main_window_visible = False
        self._overlay_mode = None

        if self.headless:
            return

        self._enqueue("stop")
        if self._thread is not None and threading.current_thread() is not self._thread:
            self._thread.join(timeout=1.5)
        self._thread = None

    def show_main_window(self) -> None:
        """Show and bring the Guardy Companion window to the front."""
        self._main_window_visible = True
        if self.headless:
            return
        self._enqueue("show_main")

    def hide_main_window(self) -> None:
        """Hide (`withdraw`) the Guardy Companion window to the System Tray."""
        self._main_window_visible = False
        if self.headless:
            return
        self._enqueue("hide_main")

    def open_extra_time_dialog(self) -> None:
        """Thread-safely open the Sunny Storybook extra-time dialog."""
        if self.headless:
            return
        self._enqueue("open_extra_time")

    def open_false_positive_dialog(self, prefill_target: str = "") -> None:
        """Thread-safely open the Sunny Storybook false-positive report dialog."""
        if self.headless:
            return
        self._enqueue("open_false_positive", prefill_target)

    def open_privacy_dialog(self) -> None:
        """Thread-safely open the Sunny Storybook privacy summary dialog."""
        if self.headless:
            return
        self._enqueue("open_privacy")

    def prompt_pairing(
        self,
        config: Any,
        *,
        on_verify: Callable[[str, str, str, str], Any],
        default_backend_url: Optional[str] = None,
        default_child_id: Optional[str] = None,
        default_device_name: Optional[str] = None,
        close_delay_ms: int = 850,
    ) -> Optional[PairingResult]:
        """Open the Sunny Storybook Pairing Wizard as a modal Toplevel on `_tk_thread`."""
        if self.headless or not self._running:
            return None
        done_event = threading.Event()
        holder: Dict[str, Optional[PairingResult]] = {"result": None}
        self._enqueue(
            "open_pairing_wizard",
            config,
            on_verify,
            default_backend_url,
            default_child_id,
            default_device_name,
            close_delay_ms,
            holder,
            done_event,
        )
        while self._running and not done_event.wait(timeout=0.25):
            pass
        return holder["result"]

    def refresh_status_once(self) -> Optional[str]:
        """Poll `status_provider()` once and apply any lock/pause/unlock transition."""
        if not self.headless and self._thread is not None:
            self._enqueue("refresh_status")
            return None
        return self._process_status_snapshot()

    def show_domain_blocked(self, domain: str) -> bool:
        """Pop up an always-on-top blocked-website card with 15-second per-domain dedup."""
        clean_domain = (domain or "").strip() or "trang web này"
        if not self.should_show_popup(f"domain_blocked:{clean_domain.lower()}"):
            return False

        title = "🛡️ Trang web này chưa được mở"
        message = f"Trang {clean_domain} đang được Bố/Mẹ tạm chặn để bé tập trung hơn nhé!"
        self._record_popup("domain_blocked", title, message, "alert", target=clean_domain)
        if not self.headless:
            self._enqueue("domain_blocked", clean_domain, title, message)
        return True

    def show_app_blocked(self, app_name: str, reason: str = "") -> bool:
        """Pop up an always-on-top blocked-app card with 15-second per-app dedup."""
        clean_app = (app_name or "").strip() or "ứng dụng này"
        if not self.should_show_popup(f"app_blocked:{clean_app.lower()}"):
            return False

        title = "🚫 Ứng dụng đang tạm khóa"
        message = f"Ứng dụng {clean_app} chưa được phép dùng lúc này nhé!"
        self._record_popup("app_blocked", title, message, "alert", target=clean_app)
        if not self.headless:
            self._enqueue("app_blocked", clean_app, reason, title, message)
        return True

    def show_notice(
        self,
        title: str,
        message: str,
        mood: str = "happy",
        *,
        dedup_key: Optional[str] = None,
    ) -> bool:
        """Pop up a general cheerful always-on-top toast card with 15-second dedup."""
        clean_title = (title or "OpenGuard Kids").strip()
        clean_msg = (message or "").strip()
        key = dedup_key or f"notice:{clean_title.lower()}:{clean_msg.lower()}"
        if not self.should_show_popup(key):
            return False

        self._record_popup("notice", clean_title, clean_msg, mood)
        if not self.headless:
            self._enqueue("notice", clean_title, clean_msg, mood)
        return True

    def handle_notification(self, title: str, message: str) -> bool:
        """Intelligently route `NotificationDispatcher` calls to rich child-friendly cards."""
        raw_title = (title or "").strip()
        raw_msg = (message or "").strip()
        lower_title = raw_title.lower()
        lower_msg = raw_msg.lower()

        # 1. Agent startup message: update welcome strip quietly without redundant toast
        if "agent đã khởi động" in lower_title:
            self._set_latest_notice("Guardy đã sẵn sàng đồng hành cùng bé hôm nay!")
            return False

        # 2. Website blocked via DNS Proxy
        if "đã chặn trang web" in lower_title or "nằm trong danh sách bị chặn" in lower_msg:
            match = re.search(r"Tên miền\s+([^\s]+)\s+nằm trong", raw_msg, flags=re.IGNORECASE)
            domain = match.group(1).strip(".") if match else raw_msg
            return self.show_domain_blocked(domain)

        # 3. Application blocked / closed by ProcessController
        if "đã chặn ứng dụng" in lower_title:
            match = re.search(
                r"Ứng dụng\s+(.+?)\s+đã bị đóng(?:\s*\((.*?)\))?\.?$",
                raw_msg,
                flags=re.IGNORECASE,
            )
            app_name = match.group(1).strip() if match else raw_msg
            reason = (match.group(2) or "").strip() if match else ""
            return self.show_app_blocked(app_name, reason)

        # 4. Device locked command: refresh lock overlay immediately
        if "thiết bị đang khóa" in lower_title:
            friendly = raw_msg or DEFAULT_LOCK_MESSAGE
            self._set_latest_notice(f"🔒 {friendly}")
            self.refresh_status_once()
            return True

        # 5. Remaining-time warning (10 / 5 / 1 min)
        if "cảnh báo thời gian" in lower_title:
            min_match = re.search(r"(\d+)\s*phút", raw_msg)
            mins = min_match.group(1) if min_match else "ít"
            return self.show_notice(
                "⏰ Sắp hết giờ chơi rồi!",
                f"Bé còn khoảng {mins} phút dùng máy hôm nay. Nhớ lưu bài sớm nhé!",
                mood="alert",
                dedup_key=f"time_warning:{mins}",
            )

        # 6. Daily quota reached
        if "hết thời gian hôm nay" in lower_title:
            return self.show_notice(
                "🌙 Đã hết giờ hôm nay rồi!",
                "Bé có 60 giây để lưu bài tập trước khi máy tạm nghỉ ngơi nhé!",
                mood="sleepy",
                dedup_key="quota_reached",
            )

        # 7. Access request approved by Parent
        if "yêu cầu đã được đồng ý" in lower_title:
            return self.show_notice(
                "🎉 Bố/Mẹ đã đồng ý!",
                raw_msg,
                mood="celebrate",
                dedup_key=f"req_approved:{lower_msg}",
            )

        # 8. Access request rejected by Parent
        if "yêu cầu đã bị từ chối" in lower_title:
            return self.show_notice(
                "💌 Lời nhắn từ Bố/Mẹ",
                raw_msg,
                mood="happy",
                dedup_key=f"req_rejected:{lower_msg}",
            )

        # 9. Bonus time granted (+15m)
        if "thưởng thêm" in lower_title or "tặng thêm" in lower_msg:
            return self.show_notice(
                "🎉 Quà tặng thời gian từ Bố/Mẹ!",
                raw_msg,
                mood="celebrate",
                dedup_key=f"bonus:{lower_msg}",
            )

        # 10. 20-20-20 eye-break gentle cheerful reminder
        if "nghỉ mắt" in lower_title or "20-20-20" in lower_title:
            return self.show_notice(
                "👀 Nghỉ mắt 20-20-20 cùng Guardy!",
                raw_msg,
                mood="happy",
                dedup_key=f"eye_break:{lower_msg}",
            )

        # 11. Transparent DNS change notice
        if "dns" in lower_title:
            return self.show_notice(
                "🛡️ Thông báo cài đặt DNS",
                raw_msg,
                mood="alert",
                dedup_key=f"dns_notice:{lower_msg}",
            )

        # 12. Request sent confirmations / generic notices
        clean_heading = raw_title.replace("OpenGuard Kids —", "").strip() or "💌 Tin nhắn từ Guardy"
        if clean_heading == "OpenGuard Kids":
            clean_heading = "💌 Tin nhắn từ Guardy"
        return self.show_notice(clean_heading, raw_msg, mood="happy")

    # ------------------------------------------------------------------
    # Internal Queue & Headless State Helpers
    # ------------------------------------------------------------------

    def _enqueue(self, cmd: str, *args: Any) -> None:
        self._ui_queue.put((cmd, args))

    def _set_latest_notice(self, text: str) -> None:
        self._latest_notice = text
        if not self.headless:
            self._enqueue("update_notice", text)

    def _record_popup(
        self,
        category: str,
        title: str,
        message: str,
        mood: str,
        *,
        target: str = "",
    ) -> None:
        self._latest_notice = message
        self.popup_events.append(
            PopupRecord(
                category=category,
                title=title,
                message=message,
                mood=mood,
                target=target,
            )
        )
        if len(self.popup_events) > 50:
            del self.popup_events[:-50]

    def _process_status_snapshot(self) -> Optional[str]:
        """Evaluate live snapshot, update headless/UI state, and return any transition."""
        try:
            snapshot = self.status_provider()
        except Exception as error:
            logger.debug("status_provider error in KidCompanionUI: %s", error)
            return None

        transition = detect_lock_transition(self._prev_snapshot, snapshot)
        self._prev_snapshot = snapshot

        if transition == "locked":
            self._overlay_mode = "locked"
            msg = snapshot.lock_message or DEFAULT_LOCK_MESSAGE
            self._latest_notice = f"🔒 {msg}"
        elif transition == "paused":
            self._overlay_mode = "paused"
            hhmm = _format_hhmm(snapshot.paused_until) if snapshot.paused_until else "--:--"
            self._latest_notice = f"🌙 Đang giờ nghỉ ngơi đến {hhmm}"
        elif transition == "unlocked":
            self._overlay_mode = None
            self._record_popup(
                "unlocked",
                "🎉 Máy đã mở khóa!",
                UNLOCK_CELEBRATION_MESSAGE,
                "celebrate",
            )

        if self._root is not None:
            self._apply_snapshot_to_widgets(snapshot, transition)

        return transition

    # ------------------------------------------------------------------
    # Dedicated Tkinter Thread & Window Construction
    # ------------------------------------------------------------------

    def _tk_thread_main(self) -> None:
        try:
            import tkinter as tk
        except Exception as error:
            logger.warning("Tkinter unavailable (%s); KidCompanionUI falling back to headless", error)
            self.headless = True
            self._ready_event.set()
            return

        try:
            root = tk.Tk()
        except Exception as error:
            logger.warning("Cannot open display for KidCompanionUI (%s); falling back to headless", error)
            self.headless = True
            self._ready_event.set()
            return

        self._root = root
        try:
            self._build_main_window(tk, root)
            self._process_status_snapshot()
            if self.auto_show_on_start:
                self._main_window_visible = True
            else:
                root.withdraw()
                self._main_window_visible = False

            root.after(QUEUE_POLL_MS, self._poll_ui_queue)
            root.after(STATUS_REFRESH_MS, self._refresh_status_tick)
            self._ready_event.set()
            logger.info("KidCompanionUI Tkinter mainloop started")
            root.mainloop()
        except Exception as error:
            logger.warning("KidCompanionUI mainloop stopped with error: %s", error)
            self._ready_event.set()
        finally:
            self._cleanup_tk_windows()
            self._clear_all_tk_refs()
            root = None
            import gc

            gc.collect()

    def _build_main_window(self, tk: Any, root: Any) -> None:
        root.title("OpenGuard Kids — Guardy Companion")
        root.configure(bg=SUNNY_THEME["bg_cream"])
        root.resizable(False, False)

        win_w, win_h = 440, 548
        sw = max(800, root.winfo_screenwidth())
        sh = max(600, root.winfo_screenheight())
        pos_x = max(20, min(sw - win_w - 28, (sw - win_w) // 2))
        pos_y = max(20, min(sh - win_h - 60, (sh - win_h) // 2))
        root.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")
        root.protocol("WM_DELETE_WINDOW", self._on_main_window_close)

        container = tk.Frame(root, bg=SUNNY_THEME["bg_cream"], padx=16, pady=12)
        container.pack(fill=tk.BOTH, expand=True)

        # --- 1. Hero Header Card (Guardy Mascot + Welcome + Status Pill) ---
        hero_border = tk.Frame(container, bg=SUNNY_THEME["border_gold"], padx=2, pady=2)
        hero_border.pack(fill=tk.X, pady=(0, 10))
        hero_card = tk.Frame(hero_border, bg=SUNNY_THEME["card_white"], padx=12, pady=10)
        hero_card.pack(fill=tk.X)

        self._mascot_canvas = tk.Canvas(
            hero_card,
            width=84,
            height=84,
            bg=SUNNY_THEME["card_white"],
            highlightthickness=0,
            bd=0,
        )
        self._mascot_canvas.pack(side=tk.LEFT, padx=(0, 10))
        draw_guardy(self._mascot_canvas, "happy")

        hero_right = tk.Frame(hero_card, bg=SUNNY_THEME["card_white"])
        hero_right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        tk.Label(
            hero_right,
            text="Xin chào! Guardy đang đồng hành cùng bé",
            font=("Segoe UI", 11, "bold"),
            fg=SUNNY_THEME["text_navy"],
            bg=SUNNY_THEME["card_white"],
            wraplength=280,
            justify=tk.LEFT,
            anchor="w",
        ).pack(anchor="w", pady=(0, 6))

        self._pill_outer = tk.Frame(
            hero_right,
            bg=SUNNY_THEME["pill_active_border"],
            padx=1,
            pady=1,
        )
        self._pill_outer.pack(anchor="w")
        self._pill_label = tk.Label(
            self._pill_outer,
            text="🟢 Đang hoạt động vui vẻ",
            font=("Segoe UI", 9, "bold"),
            fg=SUNNY_THEME["pill_active_fg"],
            bg=SUNNY_THEME["pill_active_bg"],
            padx=10,
            pady=3,
        )
        self._pill_label.pack()

        self._connection_label = tk.Label(
            hero_right,
            text="☁️ Đang kết nối cùng Bố/Mẹ",
            font=("Segoe UI", 8),
            fg=SUNNY_THEME["text_subtle"],
            bg=SUNNY_THEME["card_white"],
        )
        self._connection_label.pack(anchor="w", pady=(5, 0))

        # --- 2. Remaining Screen Time Card ---
        time_border = tk.Frame(container, bg=SUNNY_THEME["border_sky"], padx=2, pady=2)
        time_border.pack(fill=tk.X, pady=(0, 10))
        time_card = tk.Frame(time_border, bg=SUNNY_THEME["card_white"], padx=14, pady=10)
        time_card.pack(fill=tk.X)

        tk.Label(
            time_card,
            text="⏳ THỜI GIAN MÀN HÌNH HÔM NAY",
            font=("Segoe UI", 8, "bold"),
            fg="#0284C7",
            bg=SUNNY_THEME["card_white"],
        ).pack(anchor="w")

        self._time_headline_label = tk.Label(
            time_card,
            text="Đang theo dõi thời gian học & chơi",
            font=("Segoe UI", 14, "bold"),
            fg=SUNNY_THEME["text_navy"],
            bg=SUNNY_THEME["card_white"],
        )
        self._time_headline_label.pack(anchor="w", pady=(2, 6))

        self._progress_canvas = tk.Canvas(
            time_card,
            width=376,
            height=16,
            bg=SUNNY_THEME["card_white"],
            highlightthickness=0,
            bd=0,
        )
        self._progress_canvas.pack(fill=tk.X, pady=(0, 5))
        self._draw_progress_bar(1.0, SUNNY_THEME["bar_idle"])

        self._time_caption_label = tk.Label(
            time_card,
            text="Chúc bé học tập thật tập trung và vui vẻ!",
            font=("Segoe UI", 8),
            fg=SUNNY_THEME["text_slate"],
            bg=SUNNY_THEME["card_white"],
        )
        self._time_caption_label.pack(anchor="w")

        # --- 3. Latest Notice Strip ---
        notice_border = tk.Frame(container, bg=SUNNY_THEME["border_gold"], padx=2, pady=2)
        notice_border.pack(fill=tk.X, pady=(0, 12))
        notice_card = tk.Frame(notice_border, bg=SUNNY_THEME["card_warm"], padx=12, pady=8)
        notice_card.pack(fill=tk.X)

        tk.Label(
            notice_card,
            text="💌 Lời nhắn mới nhất",
            font=("Segoe UI", 8, "bold"),
            fg="#B45309",
            bg=SUNNY_THEME["card_warm"],
        ).pack(anchor="w")

        self._notice_label = tk.Label(
            notice_card,
            text=self._latest_notice,
            font=("Segoe UI", 9),
            fg=SUNNY_THEME["text_navy"],
            bg=SUNNY_THEME["card_warm"],
            wraplength=376,
            justify=tk.LEFT,
            anchor="w",
        )
        self._notice_label.pack(anchor="w", pady=(2, 0))

        # --- 4. Three Big Kid-Friendly Action Buttons ---
        self._create_storybook_button(
            tk,
            container,
            text="⏰   Xin thêm giờ (+15p)",
            bg="#E0F2FE",
            hover_bg="#BAE6FD",
            border="#7DD3FC",
            fg="#0369A1",
            command=self._open_extra_time_dialog,
        ).pack(fill=tk.X, pady=(0, 8))

        self._create_storybook_button(
            tk,
            container,
            text="🌐   Báo trang bị chặn nhầm",
            bg="#FEF3C7",
            hover_bg="#FDE68A",
            border="#FCD34D",
            fg="#92400E",
            command=lambda: self._open_false_positive_dialog(""),
        ).pack(fill=tk.X, pady=(0, 8))

        self._create_storybook_button(
            tk,
            container,
            text="🛡️   Ứng dụng này xem gì?",
            bg="#EDE9FE",
            hover_bg="#DDD6FE",
            border="#C4B5FD",
            fg="#5B21B6",
            command=self._open_privacy_dialog,
        ).pack(fill=tk.X, pady=(0, 8))

        # --- 5. Subtle Tray Hint Footer ---
        tk.Label(
            container,
            text="Nhấn nút ✕ ở góc trên để thu nhỏ Guardy xuống khay hệ thống nhé!",
            font=("Segoe UI", 8),
            fg=SUNNY_THEME["text_subtle"],
            bg=SUNNY_THEME["bg_cream"],
        ).pack(anchor="center", pady=(2, 0))

    @staticmethod
    def _create_storybook_button(
        tk: Any,
        parent: Any,
        *,
        text: str,
        bg: str,
        hover_bg: str,
        border: str,
        fg: str,
        command: Callable[[], None],
        font_size: int = 10,
        pady: int = 9,
        padx: int = 14,
    ) -> Any:
        """Build a soft pastel storybook button frame with smooth hover feedback."""
        outer = tk.Frame(parent, bg=border, padx=2, pady=2, cursor="hand2")
        inner = tk.Frame(outer, bg=bg, cursor="hand2")
        inner.pack(fill=tk.BOTH, expand=True)
        lbl = tk.Label(
            inner,
            text=text,
            font=("Segoe UI", font_size, "bold"),
            fg=fg,
            bg=bg,
            padx=padx,
            pady=pady,
            cursor="hand2",
        )
        lbl.pack(fill=tk.BOTH, expand=True)

        def _on_enter(_e: Any) -> None:
            inner.configure(bg=hover_bg)
            lbl.configure(bg=hover_bg)

        def _on_leave(_e: Any) -> None:
            inner.configure(bg=bg)
            lbl.configure(bg=bg)

        def _on_click(_e: Any) -> None:
            command()

        for widget in (outer, inner, lbl):
            widget.bind("<Enter>", _on_enter)
            widget.bind("<Leave>", _on_leave)
            widget.bind("<Button-1>", _on_click)

        return outer

    def _draw_progress_bar(self, ratio: float, fill_color: str) -> None:
        if self._progress_canvas is None:
            return
        c = self._progress_canvas
        c.delete("all")
        w = max(200, int(c.winfo_width() or 376))
        h = 14
        r = h // 2

        # Pill-shaped background track
        c.create_oval(0, 1, h, 1 + h, fill=SUNNY_THEME["bar_track"], outline="")
        c.create_oval(w - h, 1, w, 1 + h, fill=SUNNY_THEME["bar_track"], outline="")
        c.create_rectangle(r, 1, w - r, 1 + h, fill=SUNNY_THEME["bar_track"], outline="")

        clamped = max(0.0, min(1.0, float(ratio)))
        if clamped <= 0.0:
            return
        fill_w = max(h, int(w * clamped))
        c.create_oval(0, 1, h, 1 + h, fill=fill_color, outline="")
        c.create_oval(fill_w - h, 1, fill_w, 1 + h, fill=fill_color, outline="")
        if fill_w > h:
            c.create_rectangle(r, 1, fill_w - r, 1 + h, fill=fill_color, outline="")

    # ------------------------------------------------------------------
    # Queue Polling & Live Status Updates (Tkinter Main Thread ONLY)
    # ------------------------------------------------------------------

    def _poll_ui_queue(self) -> None:
        if self._root is None or not self._running:
            self._shutdown_tk_root()
            return

        while True:
            try:
                cmd, args = self._ui_queue.get_nowait()
            except queue.Empty:
                break

            if cmd == "stop":
                self._shutdown_tk_root()
                return
            elif cmd == "show_main":
                self._tk_show_main_window()
            elif cmd == "hide_main":
                self._on_main_window_close()
            elif cmd == "open_extra_time":
                self._open_extra_time_dialog()
            elif cmd == "open_false_positive":
                self._open_false_positive_dialog(args[0] if args else "")
            elif cmd == "open_privacy":
                self._open_privacy_dialog()
            elif cmd == "open_pairing_wizard":
                self._open_pairing_wizard_toplevel(*args)
            elif cmd == "refresh_status":
                self._process_status_snapshot()
            elif cmd == "update_notice":
                if self._notice_label is not None:
                    self._notice_label.configure(text=args[0])
            elif cmd == "domain_blocked":
                domain, title, message = args
                if self._notice_label is not None:
                    self._notice_label.configure(text=message)
                self._spawn_toast_card(
                    title=title,
                    message=message,
                    mood="alert",
                    border_color="#FDA4AF",
                    card_bg=SUNNY_THEME["card_coral"],
                    primary_action=(
                        "Báo chặn nhầm",
                        lambda d=domain: self._open_false_positive_dialog(d),
                    ),
                )
            elif cmd == "app_blocked":
                app_name, _reason, title, message = args
                if self._notice_label is not None:
                    self._notice_label.configure(text=message)
                self._spawn_toast_card(
                    title=title,
                    message=message,
                    mood="alert",
                    border_color="#FCD34D",
                    card_bg=SUNNY_THEME["card_warm"],
                    primary_action=(
                        "Xin Bố/Mẹ mở",
                        lambda a=app_name: self._open_false_positive_dialog(a),
                    ),
                )
            elif cmd == "notice":
                title, message, mood = args
                if self._notice_label is not None:
                    self._notice_label.configure(text=message)
                border = (
                    "#FCD34D"
                    if mood in ("celebrate", "alert")
                    else SUNNY_THEME["border_sky"]
                )
                bg = (
                    SUNNY_THEME["card_warm"]
                    if mood == "celebrate"
                    else SUNNY_THEME["card_white"]
                )
                self._spawn_toast_card(
                    title=title,
                    message=message,
                    mood=mood,
                    border_color=border,
                    card_bg=bg,
                )

        if self._root is not None and self._running:
            self._root.after(QUEUE_POLL_MS, self._poll_ui_queue)

    def _refresh_status_tick(self) -> None:
        if self._root is None or not self._running:
            return
        self._process_status_snapshot()
        if self._root is not None and self._running:
            self._root.after(STATUS_REFRESH_MS, self._refresh_status_tick)

    def _apply_snapshot_to_widgets(
        self,
        snapshot: TrayStatusSnapshot,
        transition: Optional[str],
    ) -> None:
        if self._root is None:
            return

        # 1. Update mascot mood
        desired_mood = "happy"
        if snapshot.is_locked:
            desired_mood = "locked"
        elif snapshot.paused_until is not None:
            desired_mood = "sleepy"
        elif snapshot.quota_minutes > 0 and snapshot.remaining_minutes <= 5:
            desired_mood = "alert"

        if desired_mood != self._current_mascot_mood and self._mascot_canvas is not None:
            self._current_mascot_mood = desired_mood
            draw_guardy(self._mascot_canvas, desired_mood)

        # 2. Update Status Pill & subtle offline indicator
        pill_text, pill_bg, pill_fg, pill_border = format_status_pill(snapshot)
        if self._pill_outer is not None and self._pill_label is not None:
            self._pill_outer.configure(bg=pill_border)
            self._pill_label.configure(text=pill_text, bg=pill_bg, fg=pill_fg)

        if self._connection_label is not None:
            if not snapshot.paired:
                conn_text = "🔑 Chưa ghép nối với tài khoản Bố/Mẹ"
            elif snapshot.online:
                conn_text = "☁️ Đang kết nối cùng Bố/Mẹ"
            else:
                conn_text = "🏡 Đang dùng lịch lưu sẵn trên máy"
            self._connection_label.configure(text=conn_text)

        # 3. Update Remaining Screen Time Card + progress bar
        headline, caption, ratio, bar_color = format_remaining_time_heading(snapshot)
        if self._time_headline_label is not None:
            self._time_headline_label.configure(text=headline)
        if self._time_caption_label is not None:
            self._time_caption_label.configure(text=caption)
        self._draw_progress_bar(ratio, bar_color)

        # 4. Update Notice label
        if self._notice_label is not None:
            self._notice_label.configure(text=self._latest_notice)

        # 5. Handle Automatic Always-On-Top Lock / Pause Overlay & Unlock Celebration
        if transition in ("locked", "paused"):
            self._show_or_update_lock_overlay(snapshot)
        elif transition == "unlocked":
            self._close_lock_overlay()
            self._spawn_toast_card(
                title="🎉 Máy đã mở khóa!",
                message=UNLOCK_CELEBRATION_MESSAGE,
                mood="celebrate",
                border_color="#FCD34D",
                card_bg=SUNNY_THEME["card_warm"],
            )
        elif self._overlay_win is not None and (snapshot.is_locked or snapshot.paused_until is not None):
            # Keep parent message / pause countdown fresh while overlay stays open
            self._update_existing_lock_overlay_labels(snapshot)

    def _tk_show_main_window(self) -> None:
        if self._root is None:
            return
        self._main_window_visible = True
        self._root.deiconify()
        self._root.lift()
        try:
            self._root.attributes("-topmost", True)
            self._root.after(250, lambda: self._root and self._root.attributes("-topmost", False))
            self._root.focus_force()
        except Exception:
            pass

    def _on_main_window_close(self) -> None:
        """Hide (`withdraw`) to System Tray instead of quitting the Agent!"""
        self._main_window_visible = False
        if self._root is not None:
            try:
                self._root.withdraw()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # A. Prominent Lock / Pause Overlay Window (Toplevel, -topmost)
    # ------------------------------------------------------------------

    def _overlay_texts(self, snapshot: TrayStatusSnapshot) -> Tuple[str, str, str]:
        if snapshot.is_locked:
            mood = "locked"
            heading = "🌙 Máy đang tạm khóa theo lệnh Bố/Mẹ"
            msg = (snapshot.lock_message or "").strip() or DEFAULT_LOCK_MESSAGE
        else:
            mood = "sleepy"
            hhmm = _format_hhmm(snapshot.paused_until) if snapshot.paused_until else "--:--"
            heading = f"☕ Đang giờ nghỉ ngơi đến {hhmm}"
            msg = (snapshot.lock_message or "").strip() or DEFAULT_LOCK_MESSAGE
        return mood, heading, msg

    def _show_or_update_lock_overlay(self, snapshot: TrayStatusSnapshot) -> None:
        if self._root is None:
            return
        import tkinter as tk

        if self._overlay_win is not None:
            try:
                if self._overlay_win.winfo_exists():
                    self._update_existing_lock_overlay_labels(snapshot)
                    self._overlay_win.deiconify()
                    self._overlay_win.lift()
                    self._overlay_win.attributes("-topmost", True)
                    return
            except Exception:
                self._overlay_win = None

        mood, heading, msg = self._overlay_texts(snapshot)

        win = tk.Toplevel(self._root)
        win.title("OpenGuard Kids — Giờ nghỉ ngơi")
        win.configure(bg=SUNNY_THEME["bg_cream"])
        win.resizable(False, False)
        win.attributes("-topmost", True)

        ow, oh = 460, 380
        sw = max(800, win.winfo_screenwidth())
        sh = max(600, win.winfo_screenheight())
        ox = max(20, (sw - ow) // 2)
        oy = max(20, (sh - oh) // 2)
        win.geometry(f"{ow}x{oh}+{ox}+{oy}")
        win.protocol("WM_DELETE_WINDOW", win.withdraw)

        outer = tk.Frame(win, bg=SUNNY_THEME["border_lavender"], padx=3, pady=3)
        outer.pack(fill=tk.BOTH, expand=True, padx=14, pady=14)
        card = tk.Frame(outer, bg=SUNNY_THEME["card_white"], padx=20, pady=16)
        card.pack(fill=tk.BOTH, expand=True)

        mascot = tk.Canvas(
            card,
            width=96,
            height=96,
            bg=SUNNY_THEME["card_white"],
            highlightthickness=0,
            bd=0,
        )
        mascot.pack(anchor="center", pady=(0, 8))
        draw_guardy(mascot, mood)

        heading_lbl = tk.Label(
            card,
            text=heading,
            font=("Segoe UI", 13, "bold"),
            fg="#5B21B6",
            bg=SUNNY_THEME["card_white"],
            wraplength=390,
            justify=tk.CENTER,
        )
        heading_lbl.pack(anchor="center", pady=(0, 10))

        bubble_border = tk.Frame(card, bg=SUNNY_THEME["border_lavender"], padx=2, pady=2)
        bubble_border.pack(fill=tk.X, pady=(0, 16))
        msg_lbl = tk.Label(
            bubble_border,
            text=f"“{msg}”",
            font=("Segoe UI", 10, "bold"),
            fg=SUNNY_THEME["text_navy"],
            bg=SUNNY_THEME["card_lavender"],
            wraplength=370,
            justify=tk.CENTER,
            padx=12,
            pady=10,
        )
        msg_lbl.pack(fill=tk.X)

        btn_row = tk.Frame(card, bg=SUNNY_THEME["card_white"])
        btn_row.pack(anchor="center")

        self._create_storybook_button(
            tk,
            btn_row,
            text="⏰  Xin Bố/Mẹ thêm giờ",
            bg="#E0F2FE",
            hover_bg="#BAE6FD",
            border="#7DD3FC",
            fg="#0369A1",
            command=self._open_extra_time_dialog,
            font_size=10,
            pady=8,
            padx=16,
        ).pack(side=tk.LEFT, padx=(0, 10))

        self._create_storybook_button(
            tk,
            btn_row,
            text="Đã hiểu",
            bg="#F1F5F9",
            hover_bg="#E2E8F0",
            border="#CBD5E1",
            fg=SUNNY_THEME["text_slate"],
            command=win.withdraw,
            font_size=10,
            pady=8,
            padx=14,
        ).pack(side=tk.LEFT)

        self._overlay_win = win
        self._overlay_mascot_canvas = mascot
        self._overlay_heading_label = heading_lbl
        self._overlay_msg_label = msg_lbl

    def _update_existing_lock_overlay_labels(self, snapshot: TrayStatusSnapshot) -> None:
        if self._overlay_win is None:
            return
        try:
            if not self._overlay_win.winfo_exists():
                return
            mood, heading, msg = self._overlay_texts(snapshot)
            if self._overlay_mascot_canvas is not None:
                draw_guardy(self._overlay_mascot_canvas, mood)
            if self._overlay_heading_label is not None:
                self._overlay_heading_label.configure(text=heading)
            if self._overlay_msg_label is not None:
                self._overlay_msg_label.configure(text=f"“{msg}”")
        except Exception:
            pass

    def _close_lock_overlay(self) -> None:
        if self._overlay_win is not None:
            try:
                self._overlay_win.destroy()
            except Exception:
                pass
        self._overlay_win = None
        self._overlay_mascot_canvas = None
        self._overlay_heading_label = None
        self._overlay_msg_label = None

    # ------------------------------------------------------------------
    # B. Floating Bottom-Right Always-On-Top Popup Cards (9s auto-dismiss)
    # ------------------------------------------------------------------

    def _spawn_toast_card(
        self,
        *,
        title: str,
        message: str,
        mood: str = "happy",
        border_color: str = "#BAE6FD",
        card_bg: str = "#FFFFFF",
        primary_action: Optional[Tuple[str, Callable[[], None]]] = None,
    ) -> None:
        if self._root is None:
            return
        import tkinter as tk

        # Prune closed toasts and cap simultaneous stack to 3 cards
        self._active_toasts = [t for t in self._active_toasts if self._widget_alive(t)]
        while len(self._active_toasts) >= 3:
            oldest = self._active_toasts.pop(0)
            try:
                oldest.destroy()
            except Exception:
                pass

        toast = tk.Toplevel(self._root)
        toast.overrideredirect(True)
        toast.attributes("-topmost", True)
        toast.configure(bg=border_color)

        card_w, card_h = 376, 152
        outer = tk.Frame(toast, bg=border_color, padx=3, pady=3)
        outer.pack(fill=tk.BOTH, expand=True)
        inner = tk.Frame(outer, bg=card_bg, padx=12, pady=10)
        inner.pack(fill=tk.BOTH, expand=True)

        top_row = tk.Frame(inner, bg=card_bg)
        top_row.pack(fill=tk.X)

        mini_canvas = tk.Canvas(
            top_row,
            width=54,
            height=54,
            bg=card_bg,
            highlightthickness=0,
            bd=0,
        )
        mini_canvas.pack(side=tk.LEFT, padx=(0, 10), anchor="n")
        draw_guardy(mini_canvas, mood)

        text_col = tk.Frame(top_row, bg=card_bg)
        text_col.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        tk.Label(
            text_col,
            text=title,
            font=("Segoe UI", 10, "bold"),
            fg=SUNNY_THEME["text_navy"],
            bg=card_bg,
            anchor="w",
            justify=tk.LEFT,
            wraplength=280,
        ).pack(anchor="w")

        tk.Label(
            text_col,
            text=message,
            font=("Segoe UI", 9),
            fg=SUNNY_THEME["text_slate"],
            bg=card_bg,
            anchor="w",
            justify=tk.LEFT,
            wraplength=280,
        ).pack(anchor="w", pady=(3, 0))

        def _dismiss() -> None:
            if toast in self._active_toasts:
                self._active_toasts.remove(toast)
            try:
                toast.destroy()
            except Exception:
                pass
            self._reposition_toasts()

        btn_row = tk.Frame(inner, bg=card_bg)
        btn_row.pack(fill=tk.X, pady=(10, 0))

        self._create_storybook_button(
            tk,
            btn_row,
            text="Đã hiểu",
            bg="#F1F5F9",
            hover_bg="#E2E8F0",
            border="#CBD5E1",
            fg=SUNNY_THEME["text_slate"],
            command=_dismiss,
            font_size=9,
            pady=4,
            padx=12,
        ).pack(side=tk.RIGHT)

        if primary_action is not None:
            action_label, action_cb = primary_action

            def _run_action() -> None:
                _dismiss()
                action_cb()

            self._create_storybook_button(
                tk,
                btn_row,
                text=action_label,
                bg="#FEF3C7",
                hover_bg="#FDE68A",
                border="#FCD34D",
                fg="#92400E",
                command=_run_action,
                font_size=9,
                pady=4,
                padx=12,
            ).pack(side=tk.RIGHT, padx=(0, 8))

        toast.geometry(f"{card_w}x{card_h}+0+0")
        self._active_toasts.append(toast)
        self._reposition_toasts()
        toast.after(POPUP_AUTO_DISMISS_MS, _dismiss)

    def _reposition_toasts(self) -> None:
        if self._root is None:
            return
        sw = max(800, self._root.winfo_screenwidth())
        sh = max(600, self._root.winfo_screenheight())
        card_w, card_h = 376, 152
        margin_right = 20
        margin_bottom = 58
        gap = 10

        self._active_toasts = [t for t in self._active_toasts if self._widget_alive(t)]
        for idx, toast in enumerate(reversed(self._active_toasts)):
            x = max(12, sw - card_w - margin_right)
            y = max(12, sh - margin_bottom - (idx + 1) * card_h - idx * gap)
            try:
                toast.geometry(f"{card_w}x{card_h}+{x}+{y}")
                toast.lift()
            except Exception:
                pass

    @staticmethod
    def _widget_alive(widget: Any) -> bool:
        try:
            return bool(widget is not None and widget.winfo_exists())
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Kid-Friendly Action Dialogs (Extra Time, False Positive, Privacy)
    # ------------------------------------------------------------------

    def _close_active_dialog(self) -> None:
        if self._widget_alive(self._active_dialog):
            try:
                self._active_dialog.destroy()
            except Exception:
                pass
        self._active_dialog = None

    def _open_extra_time_dialog(self) -> None:
        self._open_request_dialog(
            title="Xin thêm 15 phút",
            heading="⏰ Bé muốn nhắn gì với Bố/Mẹ để xin thêm 15 phút?",
            chips=EXTRA_TIME_CHIPS,
            show_target_input=False,
            prefill_target="",
            default_value="15m",
            submit_callback=self.on_request_extra_time,
            success_notice="💌 Đã gửi lời nhắn xin thêm 15 phút tới Bố/Mẹ rồi nhé!",
        )

    def _open_false_positive_dialog(self, prefill_target: str = "") -> None:
        self._open_request_dialog(
            title="Báo trang bị chặn nhầm",
            heading="🌐 Trang web hoặc ứng dụng nào cần nhờ Bố/Mẹ mở giúp?",
            chips=FALSE_POSITIVE_CHIPS,
            show_target_input=True,
            prefill_target=prefill_target,
            default_value="app_or_domain",
            submit_callback=self.on_report_false_positive,
            success_notice="💌 Đã gửi báo cáo tới Bố/Mẹ để kiểm tra giúp bé nhé!",
        )

    def _open_request_dialog(
        self,
        *,
        title: str,
        heading: str,
        chips: Tuple[str, ...],
        show_target_input: bool,
        prefill_target: str,
        default_value: str,
        submit_callback: Optional[Callable[[str, str], None]],
        success_notice: str,
    ) -> None:
        if self._root is None:
            return
        import tkinter as tk
        from tkinter import messagebox

        self._close_active_dialog()

        dlg = tk.Toplevel(self._root)
        dlg.title(f"OpenGuard Kids — {title}")
        dlg.configure(bg=SUNNY_THEME["bg_cream"])
        dlg.resizable(False, False)
        dlg.attributes("-topmost", True)

        dw = 430
        dh = 430 if show_target_input else 375
        sw = max(800, dlg.winfo_screenwidth())
        sh = max(600, dlg.winfo_screenheight())
        dlg.geometry(f"{dw}x{dh}+{(sw - dw) // 2}+{(sh - dh) // 2}")
        self._active_dialog = dlg

        outer = tk.Frame(dlg, bg=SUNNY_THEME["border_gold"], padx=2, pady=2)
        outer.pack(fill=tk.BOTH, expand=True, padx=14, pady=14)
        card = tk.Frame(outer, bg=SUNNY_THEME["card_white"], padx=16, pady=14)
        card.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            card,
            text=heading,
            font=("Segoe UI", 11, "bold"),
            fg=SUNNY_THEME["text_navy"],
            bg=SUNNY_THEME["card_white"],
            wraplength=365,
            justify=tk.LEFT,
        ).pack(anchor="w", pady=(0, 10))

        target_entry: Any = None
        if show_target_input:
            tk.Label(
                card,
                text="Tên trang web hoặc ứng dụng (tùy chọn):",
                font=("Segoe UI", 9, "bold"),
                fg=SUNNY_THEME["text_slate"],
                bg=SUNNY_THEME["card_white"],
            ).pack(anchor="w")
            entry_border = tk.Frame(card, bg=SUNNY_THEME["border_sky"], padx=1, pady=1)
            entry_border.pack(fill=tk.X, pady=(3, 10))
            target_entry = tk.Entry(
                entry_border,
                font=("Segoe UI", 10),
                fg=SUNNY_THEME["text_navy"],
                bg="#F8FAFC",
                relief="flat",
            )
            target_entry.pack(fill=tk.X, ipady=4, padx=4)
            if prefill_target:
                target_entry.insert(0, prefill_target)

        tk.Label(
            card,
            text="Chọn nhanh lời nhắn (1 chạm):",
            font=("Segoe UI", 9, "bold"),
            fg=SUNNY_THEME["text_slate"],
            bg=SUNNY_THEME["card_white"],
        ).pack(anchor="w", pady=(0, 4))

        reason_box_holder: Dict[str, Any] = {}

        def _pick_chip(chip_text: str) -> None:
            box = reason_box_holder.get("box")
            if box is not None:
                box.delete("1.0", tk.END)
                box.insert("1.0", chip_text)
                box.configure(fg=SUNNY_THEME["text_navy"])
                box.focus_set()

        for chip in chips:
            chip_btn = tk.Label(
                card,
                text=f"✨ {chip}",
                font=("Segoe UI", 9),
                fg="#0369A1",
                bg="#F0F9FF",
                padx=10,
                pady=4,
                anchor="w",
                cursor="hand2",
            )
            chip_btn.pack(fill=tk.X, pady=2)
            chip_btn.bind("<Enter>", lambda _e, w=chip_btn: w.configure(bg="#E0F2FE"))
            chip_btn.bind("<Leave>", lambda _e, w=chip_btn: w.configure(bg="#F0F9FF"))
            chip_btn.bind("<Button-1>", lambda _e, c=chip: _pick_chip(c))

        tk.Label(
            card,
            text="Hoặc tự viết lời nhắn cho Bố/Mẹ:",
            font=("Segoe UI", 9, "bold"),
            fg=SUNNY_THEME["text_slate"],
            bg=SUNNY_THEME["card_white"],
        ).pack(anchor="w", pady=(8, 3))

        text_border = tk.Frame(card, bg=SUNNY_THEME["border_sky"], padx=1, pady=1)
        text_border.pack(fill=tk.X)
        reason_box = tk.Text(
            text_border,
            height=3,
            font=("Segoe UI", 10),
            fg=SUNNY_THEME["text_navy"],
            bg="#F8FAFC",
            relief="flat",
            padx=6,
            pady=4,
        )
        reason_box.pack(fill=tk.X)
        reason_box_holder["box"] = reason_box

        btn_row = tk.Frame(card, bg=SUNNY_THEME["card_white"])
        btn_row.pack(fill=tk.X, pady=(12, 0))

        def _submit() -> None:
            raw_reason = reason_box.get("1.0", "end-1c")
            valid, cleaned_reason, err_msg = validate_request_reason(raw_reason)
            if not valid:
                messagebox.showwarning(
                    "Bé chưa viết lời nhắn",
                    err_msg or "Bé hãy chọn hoặc viết lời nhắn trước khi gửi nhé!",
                    parent=dlg,
                )
                return

            requested_value = default_value
            if target_entry is not None:
                entered = target_entry.get().strip()
                if entered:
                    requested_value = entered

            if submit_callback is not None:
                try:
                    submit_callback(requested_value, cleaned_reason)
                except Exception as error:
                    logger.warning("Access request callback failed: %s", error)

            self._latest_notice = success_notice
            if self._notice_label is not None:
                self._notice_label.configure(text=success_notice)
            dlg.destroy()
            self._spawn_toast_card(
                title="💌 Đã gửi tới Bố/Mẹ!",
                message=success_notice,
                mood="happy",
                border_color=SUNNY_THEME["border_mint"],
                card_bg=SUNNY_THEME["card_white"],
            )

        self._create_storybook_button(
            tk,
            btn_row,
            text="💌 Gửi cho Bố/Mẹ",
            bg="#DCFCE7",
            hover_bg="#BBF7D0",
            border="#86EFAC",
            fg="#166534",
            command=_submit,
            font_size=10,
            pady=6,
            padx=14,
        ).pack(side=tk.RIGHT)

        self._create_storybook_button(
            tk,
            btn_row,
            text="Đóng",
            bg="#F1F5F9",
            hover_bg="#E2E8F0",
            border="#CBD5E1",
            fg=SUNNY_THEME["text_slate"],
            command=dlg.destroy,
            font_size=10,
            pady=6,
            padx=12,
        ).pack(side=tk.RIGHT, padx=(0, 8))

    def _open_privacy_dialog(self) -> None:
        if self._root is None:
            return
        import tkinter as tk

        self._close_active_dialog()

        dlg = tk.Toplevel(self._root)
        dlg.title("OpenGuard Kids — Ứng dụng này xem gì?")
        dlg.configure(bg=SUNNY_THEME["bg_cream"])
        dlg.resizable(False, False)
        dlg.attributes("-topmost", True)

        dw, dh = 440, 420
        sw = max(800, dlg.winfo_screenwidth())
        sh = max(600, dlg.winfo_screenheight())
        dlg.geometry(f"{dw}x{dh}+{(sw - dw) // 2}+{(sh - dh) // 2}")
        self._active_dialog = dlg

        outer = tk.Frame(dlg, bg=SUNNY_THEME["border_mint"], padx=2, pady=2)
        outer.pack(fill=tk.BOTH, expand=True, padx=14, pady=14)
        card = tk.Frame(outer, bg=SUNNY_THEME["card_white"], padx=18, pady=14)
        card.pack(fill=tk.BOTH, expand=True)

        header_row = tk.Frame(card, bg=SUNNY_THEME["card_white"])
        header_row.pack(fill=tk.X, pady=(0, 8))

        mascot = tk.Canvas(
            header_row,
            width=56,
            height=56,
            bg=SUNNY_THEME["card_white"],
            highlightthickness=0,
            bd=0,
        )
        mascot.pack(side=tk.LEFT, padx=(0, 10))
        draw_guardy(mascot, "happy")

        tk.Label(
            header_row,
            text="🛡️ Guardy luôn tôn trọng quyền riêng tư của bé!",
            font=("Segoe UI", 11, "bold"),
            fg=SUNNY_THEME["text_navy"],
            bg=SUNNY_THEME["card_white"],
            wraplength=290,
            justify=tk.LEFT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        summary_border = tk.Frame(card, bg=SUNNY_THEME["border_sky"], padx=1, pady=1)
        summary_border.pack(fill=tk.BOTH, expand=True, pady=(0, 12))
        tk.Label(
            summary_border,
            text=PRIVACY_SUMMARY_TEXT,
            font=("Segoe UI", 9),
            fg=SUNNY_THEME["text_navy"],
            bg="#F8FAFC",
            justify=tk.LEFT,
            anchor="nw",
            wraplength=365,
            padx=12,
            pady=10,
        ).pack(fill=tk.BOTH, expand=True)

        self._create_storybook_button(
            tk,
            card,
            text="👍 Con đã hiểu!",
            bg="#E0F2FE",
            hover_bg="#BAE6FD",
            border="#7DD3FC",
            fg="#0369A1",
            command=dlg.destroy,
            font_size=10,
            pady=6,
            padx=18,
        ).pack(anchor="center")

    # ------------------------------------------------------------------
    # Shutdown Cleanup
    # ------------------------------------------------------------------

    def _shutdown_tk_root(self) -> None:
        self._cleanup_tk_windows()
        if self._root is not None:
            try:
                self._root.quit()
            except Exception:
                pass
            try:
                self._root.destroy()
            except Exception:
                pass
            self._root = None

    def _cleanup_tk_windows(self) -> None:
        self._close_pairing_wizard_toplevel()
        self._close_active_dialog()
        self._close_lock_overlay()
        for toast in list(self._active_toasts):
            try:
                toast.destroy()
            except Exception:
                pass
        self._active_toasts.clear()

    def _close_pairing_wizard_toplevel(self) -> None:
        if self._widget_alive(self._pairing_wizard_win):
            try:
                self._pairing_wizard_win.destroy()
            except Exception:
                pass
        self._pairing_wizard_win = None
        if self._pairing_wizard_done_event is not None:
            self._pairing_wizard_done_event.set()
            self._pairing_wizard_done_event = None

    def _open_pairing_wizard_toplevel(
        self,
        config: Any,
        on_verify: Callable[[str, str, str, str], Any],
        default_backend_url: Optional[str],
        default_child_id: Optional[str],
        default_device_name: Optional[str],
        close_delay_ms: int,
        holder: Dict[str, Optional[PairingResult]],
        done_event: threading.Event,
    ) -> None:
        if self._root is None:
            done_event.set()
            return
        import tkinter as tk

        self._close_pairing_wizard_toplevel()
        win = tk.Toplevel(self._root)
        self._pairing_wizard_win = win
        self._pairing_wizard_done_event = done_event

        def _on_wizard_done(res: Optional[PairingResult]) -> None:
            holder["result"] = res
            self._pairing_wizard_win = None
            self._pairing_wizard_done_event = None
            try:
                if self._widget_alive(win):
                    win.destroy()
            except Exception:
                pass
            done_event.set()

        _mount_pairing_wizard(
            tk,
            win,
            config=config,
            on_verify=on_verify,
            on_done=_on_wizard_done,
            default_backend_url=default_backend_url,
            default_child_id=default_child_id,
            default_device_name=default_device_name,
            close_delay_ms=close_delay_ms,
        )

    def _clear_all_tk_refs(self) -> None:
        """Drop all Tkinter widget references on the owning Tcl thread before exit."""
        self._mascot_canvas = None
        self._pill_outer = None
        self._pill_label = None
        self._connection_label = None
        self._time_headline_label = None
        self._time_caption_label = None
        self._progress_canvas = None
        self._notice_label = None
        self._overlay_win = None
        self._overlay_mascot_canvas = None
        self._overlay_heading_label = None
        self._overlay_msg_label = None
        self._active_dialog = None
        self._pairing_wizard_win = None
        if self._pairing_wizard_done_event is not None:
            self._pairing_wizard_done_event.set()
            self._pairing_wizard_done_event = None
        self._active_toasts.clear()
        self._root = None
        while True:
            try:
                self._ui_queue.get_nowait()
            except queue.Empty:
                break


# ---------------------------------------------------------------------------
# Sunny Storybook GUI Pairing Wizard (Zero-PowerShell Desktop Enrollment)
# ---------------------------------------------------------------------------


def _resolve_default_device_name(config: Any, override: Optional[str] = None) -> str:
    candidate = (
        (override or "").strip()
        or str(getattr(config, "device_name", "") or "").strip()
        or (os.getenv("COMPUTERNAME") or "").strip()
    )
    if candidate:
        return candidate
    try:
        host = socket.gethostname().strip()
        if host:
            return host
    except Exception:
        pass
    return "May-Tinh-Cua-Be"


def _default_pairing_verify(
    config: Any,
    code: str,
    child_id: str,
    backend_url: str,
    device_name: str,
) -> PairingResult:
    """Default synchronous wrapper that runs `verify_pairing_code` on a fresh event loop."""
    clean_url = (backend_url or "http://localhost:8000").strip().rstrip("/")
    pairing_cfg = replace(
        config,
        backend_base_url=clean_url,
        pairing_code=code,
        child_id=child_id,
        device_name=device_name,
    )
    temp_client = HTTPClient(
        base_url=pairing_cfg.backend_base_url,
        timeout=float(getattr(pairing_cfg, "http_timeout_seconds", 10.0)),
        agent_version=str(getattr(pairing_cfg, "agent_version", "0.1.0")),
        tls_pins_sha256=getattr(pairing_cfg, "tls_pins_sha256", None),
        env=str(getattr(pairing_cfg, "env", "production")),
    )
    return asyncio.run(verify_pairing_code(temp_client, pairing_cfg))


def _mount_pairing_wizard(
    tk: Any,
    win: Any,
    *,
    config: Any,
    on_verify: Callable[[str, str, str, str], Any],
    on_done: Callable[[Optional[PairingResult]], None],
    default_backend_url: Optional[str] = None,
    default_child_id: Optional[str] = None,
    default_device_name: Optional[str] = None,
    close_delay_ms: int = 850,
) -> None:
    """Build the Sunny Storybook Pairing Wizard inside `win` (`tk.Tk` or `tk.Toplevel`)."""
    win_w = 440
    collapsed_base_h = 460
    expanded_base_h = 626

    win.title("OpenGuard Kids — Ghép nối thiết bị")
    win.configure(bg=SUNNY_THEME["bg_cream"])
    win.resizable(False, False)
    try:
        win.attributes("-topmost", True)
    except Exception:
        pass

    state: Dict[str, Any] = {
        "busy": False,
        "closed": False,
        "completed": False,
        "expanded": False,
        "placeholder": False,
        "result": None,
    }
    verify_queue: "queue.Queue[PairingResult]" = queue.Queue()

    def _apply_geometry(expanded: bool, *, recenter: bool = False) -> None:
        try:
            win.update_idletasks()
            base_h = expanded_base_h if expanded else collapsed_base_h
            req_h = int(win.winfo_reqheight() or base_h)
            target_h = max(base_h, req_h)
            sw = max(800, int(win.winfo_screenwidth()))
            sh = max(600, int(win.winfo_screenheight()))
            if recenter:
                pos_x = max(20, (sw - win_w) // 2)
                pos_y = max(20, (sh - target_h) // 2)
            else:
                pos_x = max(20, int(win.winfo_x()))
                pos_y = max(20, min(sh - target_h - 40, int(win.winfo_y())))
            win.geometry(f"{win_w}x{target_h}+{pos_x}+{pos_y}")
        except Exception:
            pass

    def _finish(res: Optional[PairingResult]) -> None:
        if state["closed"]:
            return
        state["closed"] = True
        on_done(res)

    def _on_cancel() -> None:
        if state["completed"]:
            _finish(state["result"])
            return
        if state["busy"]:
            # Allow user to close window cleanly even if network call is slow
            _finish(None)
            return
        _finish(None)

    win.protocol("WM_DELETE_WINDOW", _on_cancel)

    container = tk.Frame(win, bg=SUNNY_THEME["bg_cream"], padx=14, pady=12)
    container.pack(fill=tk.BOTH, expand=True)

    card_border = tk.Frame(container, bg=SUNNY_THEME["border_gold"], padx=2, pady=2)
    card_border.pack(fill=tk.BOTH, expand=True)
    card = tk.Frame(card_border, bg=SUNNY_THEME["card_white"], padx=18, pady=14)
    card.pack(fill=tk.BOTH, expand=True)

    # --- 1. Smiling Guardy Mascot + Title + Subtitle ---
    mascot_canvas = tk.Canvas(
        card,
        width=78,
        height=78,
        bg=SUNNY_THEME["card_white"],
        highlightthickness=0,
        bd=0,
    )
    mascot_canvas.pack(anchor="center", pady=(0, 4))
    draw_guardy(mascot_canvas, "happy")

    tk.Label(
        card,
        text="Ghép nối máy tính của Bé",
        font=("Segoe UI", 13, "bold"),
        fg=SUNNY_THEME["text_navy"],
        bg=SUNNY_THEME["card_white"],
        justify=tk.CENTER,
    ).pack(anchor="center")

    tk.Label(
        card,
        text="Nhập mã 8 ký tự tạo trên Bảng điều khiển Phụ huynh",
        font=("Segoe UI", 9),
        fg=SUNNY_THEME["text_slate"],
        bg=SUNNY_THEME["card_white"],
        wraplength=370,
        justify=tk.CENTER,
    ).pack(anchor="center", pady=(2, 12))

    # --- 2. Big 8-character Pairing Code Entry ---
    code_border = tk.Frame(card, bg="#7DD3FC", padx=2, pady=2)
    code_border.pack(fill=tk.X)
    code_inner = tk.Frame(code_border, bg="#F8FAFC", padx=8, pady=4)
    code_inner.pack(fill=tk.X)

    code_entry = tk.Entry(
        code_inner,
        font=("Consolas", 20, "bold"),
        fg=SUNNY_THEME["text_navy"],
        bg="#F8FAFC",
        disabledbackground="#F1F5F9",
        disabledforeground="#64748B",
        justify=tk.CENTER,
        relief="flat",
        insertbackground=SUNNY_THEME["text_navy"],
    )
    code_entry.pack(fill=tk.X, ipady=4)

    tk.Label(
        card,
        text=f"{PAIRING_CODE_PLACEHOLDER}  •  Tự động viết hoa & bỏ khoảng trắng",
        font=("Segoe UI", 8),
        fg=SUNNY_THEME["text_subtle"],
        bg=SUNNY_THEME["card_white"],
    ).pack(anchor="center", pady=(4, 8))

    def _show_placeholder() -> None:
        state["placeholder"] = True
        code_entry.delete(0, tk.END)
        code_entry.configure(fg="#94A3B8", font=("Consolas", 17))
        code_entry.insert(0, PAIRING_CODE_PLACEHOLDER)

    def _clear_placeholder() -> None:
        if not state["placeholder"]:
            return
        state["placeholder"] = False
        code_entry.delete(0, tk.END)
        code_entry.configure(fg=SUNNY_THEME["text_navy"], font=("Consolas", 20, "bold"))

    def _on_code_focus_in(_e: Any = None) -> None:
        _clear_placeholder()

    def _on_code_focus_out(_e: Any = None) -> None:
        if not state["placeholder"] and not code_entry.get().strip():
            _show_placeholder()

    def _normalize_code_live(_e: Any = None) -> None:
        if state["placeholder"] or state["busy"]:
            return
        raw_val = code_entry.get()
        cleaned_val = re.sub(r"[\s\-–—]+", "", raw_val).upper()[:8]
        if cleaned_val != raw_val:
            try:
                cursor_idx = int(code_entry.index(tk.INSERT))
            except Exception:
                cursor_idx = len(cleaned_val)
            code_entry.delete(0, tk.END)
            code_entry.insert(0, cleaned_val)
            code_entry.icursor(min(len(cleaned_val), cursor_idx))

    code_entry.bind("<FocusIn>", _on_code_focus_in)
    code_entry.bind("<FocusOut>", _on_code_focus_out)
    code_entry.bind("<KeyRelease>", _normalize_code_live)
    code_entry.bind("<<Paste>>", lambda _e: win.after(10, _normalize_code_live))

    initial_code = re.sub(
        r"[\s\-–—]+",
        "",
        str(getattr(config, "pairing_code", "") or ""),
    ).upper()[:8]
    if initial_code:
        code_entry.insert(0, initial_code)
    else:
        _show_placeholder()

    # --- 3. Collapsible "⚙️ Cài đặt nâng cao" Section ---
    adv_wrapper = tk.Frame(card, bg=SUNNY_THEME["card_white"])
    adv_wrapper.pack(fill=tk.X, pady=(0, 6))

    adv_toggle_lbl = tk.Label(
        adv_wrapper,
        text="▶  ⚙️ Cài đặt nâng cao",
        font=("Segoe UI", 9, "bold"),
        fg="#0369A1",
        bg="#F0F9FF",
        padx=10,
        pady=5,
        anchor="w",
        cursor="hand2",
    )
    adv_toggle_lbl.pack(fill=tk.X)
    adv_toggle_lbl.bind("<Enter>", lambda _e: adv_toggle_lbl.configure(bg="#E0F2FE"))
    adv_toggle_lbl.bind("<Leave>", lambda _e: adv_toggle_lbl.configure(bg="#F0F9FF"))

    adv_border = tk.Frame(adv_wrapper, bg=SUNNY_THEME["border_sky"], padx=1, pady=1)
    adv_panel = tk.Frame(adv_border, bg="#F8FAFC", padx=10, pady=8)
    adv_panel.pack(fill=tk.X)

    def _make_adv_field(label_text: str, prefill: str) -> Any:
        tk.Label(
            adv_panel,
            text=label_text,
            font=("Segoe UI", 8, "bold"),
            fg=SUNNY_THEME["text_slate"],
            bg="#F8FAFC",
        ).pack(anchor="w")
        f_border = tk.Frame(adv_panel, bg="#CBD5E1", padx=1, pady=1)
        f_border.pack(fill=tk.X, pady=(2, 6))
        ent = tk.Entry(
            f_border,
            font=("Segoe UI", 9),
            fg=SUNNY_THEME["text_navy"],
            bg="#FFFFFF",
            disabledbackground="#F1F5F9",
            relief="flat",
        )
        ent.pack(fill=tk.X, ipady=3, padx=4)
        if prefill:
            ent.insert(0, prefill)
        return ent

    init_backend_url = (
        (default_backend_url or "").strip()
        or str(getattr(config, "backend_base_url", "") or "").strip()
        or "http://localhost:8000"
    )
    init_child_id = (
        (default_child_id or "").strip()
        or (load_child_id() or "").strip()
        or str(getattr(config, "child_id", "") or "").strip()
    )
    init_device_name = _resolve_default_device_name(config, default_device_name)

    backend_entry = _make_adv_field("Backend URL (Máy chủ):", init_backend_url)
    child_entry = _make_adv_field("Child ID (Mã hồ sơ Bé):", init_child_id)
    device_entry = _make_adv_field("Device Name (Tên máy tính):", init_device_name)

    def _set_advanced_expanded(expand: bool) -> None:
        state["expanded"] = bool(expand)
        if state["expanded"]:
            adv_toggle_lbl.configure(text="▼  ⚙️ Cài đặt nâng cao")
            adv_border.pack(fill=tk.X, pady=(4, 0))
        else:
            adv_toggle_lbl.configure(text="▶  ⚙️ Cài đặt nâng cao")
            adv_border.pack_forget()
        _apply_geometry(state["expanded"], recenter=False)

    adv_toggle_lbl.bind(
        "<Button-1>",
        lambda _e: _set_advanced_expanded(not state["expanded"]),
    )

    # --- 4. Clean Inline Status / Error Label ---
    status_lbl = tk.Label(
        card,
        text="Sẵn sàng kết nối với Bảng điều khiển Phụ huynh ✨",
        font=("Segoe UI", 9, "bold"),
        fg=SUNNY_THEME["text_subtle"],
        bg=SUNNY_THEME["card_white"],
        wraplength=368,
        justify=tk.CENTER,
        height=2,
    )
    status_lbl.pack(fill=tk.X, pady=(2, 8))

    def _set_status(msg: str, fg: str, border_hex: str, mood: str) -> None:
        status_lbl.configure(text=msg, fg=fg)
        code_border.configure(bg=border_hex)
        draw_guardy(mascot_canvas, mood)

    def _set_inputs_enabled(enabled: bool) -> None:
        st = "normal" if enabled else "disabled"
        for ent in (code_entry, backend_entry, child_entry, device_entry):
            try:
                ent.configure(state=st)
            except Exception:
                pass

    # --- 5. Async Background Verification & Result Polling ---
    def _poll_verify_queue() -> None:
        if state["closed"]:
            return
        try:
            res = verify_queue.get_nowait()
        except queue.Empty:
            win.after(80, _poll_verify_queue)
            return

        if res.success:
            state["result"] = res
            state["completed"] = True
            _set_status("🎉 Ghép nối thành công!", "#15803D", "#86EFAC", "celebrate")
            win.after(max(100, int(close_delay_ms)), lambda: _finish(res))
            return

        state["busy"] = False
        _set_inputs_enabled(True)
        err_text = format_pairing_error_message(res)
        _set_status(f"⚠️ {err_text}", "#BE123C", "#FDA4AF", "alert")
        if getattr(res, "error_code", None) in (404, 408, 503) and not state["expanded"]:
            _set_advanced_expanded(True)

    def _on_submit() -> None:
        if state["busy"] or state["completed"] or state["closed"]:
            return

        raw_code = "" if state["placeholder"] else code_entry.get()
        valid, cleaned_code, code_err = normalize_pairing_code(raw_code)
        if not valid:
            _set_status(
                f"⚠️ {code_err or 'Mã ghép nối chưa hợp lệ.'}",
                "#BE123C",
                "#FDA4AF",
                "alert",
            )
            code_entry.focus_set()
            return

        backend_url = backend_entry.get().strip().rstrip("/")
        if not backend_url:
            if not state["expanded"]:
                _set_advanced_expanded(True)
            _set_status(
                "⚠️ Vui lòng nhập Backend URL trong mục Cài đặt nâng cao.",
                "#BE123C",
                "#FDA4AF",
                "alert",
            )
            backend_entry.focus_set()
            return

        child_id = child_entry.get().strip()
        if not child_id:
            if not state["expanded"]:
                _set_advanced_expanded(True)
            _set_status(
                "⚠️ Vui lòng nhập Child ID (Mã hồ sơ Bé) trong Cài đặt nâng cao.",
                "#BE123C",
                "#FDA4AF",
                "alert",
            )
            child_entry.focus_set()
            return

        device_name = device_entry.get().strip() or init_device_name

        # Keep normalized uppercase 8-char code cleanly displayed
        _clear_placeholder()
        code_entry.delete(0, tk.END)
        code_entry.insert(0, cleaned_code)

        state["busy"] = True
        _set_inputs_enabled(False)
        _set_status("⏳ Đang kết nối & xác thực...", "#0369A1", "#7DD3FC", "happy")

        def _worker() -> None:
            try:
                outcome = on_verify(cleaned_code, child_id, backend_url, device_name)
                if inspect.isawaitable(outcome):
                    outcome = asyncio.run(outcome)
            except Exception as exc:
                logger.warning("Pairing wizard verification error: %s", exc)
                outcome = PairingResult(
                    success=False,
                    error=str(exc),
                    error_code=500,
                )
            verify_queue.put(outcome)

        threading.Thread(
            target=_worker,
            name="PairingWizardVerifyWorker",
            daemon=True,
        ).start()
        win.after(80, _poll_verify_queue)

    # --- 6. Bottom Buttons ("🔗 Ghép nối ngay" + "Hủy") ---
    btn_row = tk.Frame(card, bg=SUNNY_THEME["card_white"])
    btn_row.pack(fill=tk.X, pady=(2, 0))

    KidCompanionUI._create_storybook_button(
        tk,
        btn_row,
        text="🔗  Ghép nối ngay",
        bg="#DCFCE7",
        hover_bg="#BBF7D0",
        border="#86EFAC",
        fg="#166534",
        command=_on_submit,
        font_size=11,
        pady=9,
        padx=18,
    ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

    KidCompanionUI._create_storybook_button(
        tk,
        btn_row,
        text="Hủy",
        bg="#F1F5F9",
        hover_bg="#E2E8F0",
        border="#CBD5E1",
        fg=SUNNY_THEME["text_slate"],
        command=_on_cancel,
        font_size=10,
        pady=9,
        padx=18,
    ).pack(side=tk.RIGHT)

    def _on_window_keypress(event: Any) -> None:
        if state["busy"] or state["completed"]:
            return
        focused = win.focus_get()
        if focused in (code_entry, backend_entry, child_entry, device_entry):
            return
        ch = getattr(event, "char", "") or ""
        if ch and re.fullmatch(r"[A-Za-z0-9]", ch):
            _clear_placeholder()
            code_entry.focus_set()
            code_entry.insert(tk.END, ch.upper())
            _normalize_code_live()

    win.bind("<Return>", lambda _e: _on_submit())
    win.bind("<Escape>", lambda _e: _on_cancel())
    win.bind("<KeyPress>", _on_window_keypress)

    _apply_geometry(False, recenter=True)
    try:
        win.lift()
        card.focus_force()
    except Exception:
        pass


def prompt_pairing_gui(
    config: Any,
    *,
    on_verify: Optional[Callable[[str, str, str, str], Any]] = None,
    headless: Optional[bool] = None,
    companion_ui: Optional[KidCompanionUI] = None,
    default_backend_url: Optional[str] = None,
    default_child_id: Optional[str] = None,
    default_device_name: Optional[str] = None,
    close_delay_ms: int = 850,
) -> Optional[PairingResult]:
    """Open the Sunny Storybook GUI Pairing Wizard and return `PairingResult` or `None`.

    100% headless-safe: returns `None` immediately without spawning any Tkinter
    window when `headless=True` or `PYTEST_CURRENT_TEST` is active.
    """
    is_headless = (
        headless if headless is not None else bool(os.getenv("PYTEST_CURRENT_TEST"))
    )
    if is_headless:
        logger.info("prompt_pairing_gui skipped in headless mode")
        return None

    verify_cb: Callable[[str, str, str, str], Any] = (
        on_verify
        if on_verify is not None
        else (
            lambda code, cid, url, dev: _default_pairing_verify(
                config, code, cid, url, dev
            )
        )
    )

    # If KidCompanionUI already owns a live Tk thread, open as a modal Toplevel there
    if (
        companion_ui is not None
        and companion_ui.is_running
        and not companion_ui.headless
    ):
        return companion_ui.prompt_pairing(
            config,
            on_verify=verify_cb,
            default_backend_url=default_backend_url,
            default_child_id=default_child_id,
            default_device_name=default_device_name,
            close_delay_ms=close_delay_ms,
        )

    try:
        import tkinter as tk

        root = tk.Tk()
    except Exception as error:
        logger.warning("Tkinter unavailable for prompt_pairing_gui (%s)", error)
        return None

    holder: Dict[str, Optional[PairingResult]] = {"result": None}

    def _on_standalone_done(res: Optional[PairingResult]) -> None:
        holder["result"] = res
        try:
            root.quit()
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass

    try:
        _mount_pairing_wizard(
            tk,
            root,
            config=config,
            on_verify=verify_cb,
            on_done=_on_standalone_done,
            default_backend_url=default_backend_url,
            default_child_id=default_child_id,
            default_device_name=default_device_name,
            close_delay_ms=close_delay_ms,
        )
        root.mainloop()
    except Exception as error:
        logger.warning("Standalone GUI Pairing Wizard stopped with error: %s", error)
        try:
            root.destroy()
        except Exception:
            pass
    finally:
        root = None
        gc.collect()

    return holder["result"]
