"""Windows System Tray UI, reason-input dialogs, warning tracker, and toast notifications."""

import os
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from agent.core.logging import get_logger

logger = get_logger("tray_app")

try:
    import pystray  # type: ignore
    from PIL import Image, ImageDraw  # type: ignore

    HAS_PYSTRAY = True
except ImportError:
    HAS_PYSTRAY = False


WARNING_THRESHOLDS: Tuple[int, ...] = (10, 5, 1)

REQUEST_DIALOG_CONFIG: Dict[str, Dict[str, str]] = {
    "extra_time": {
        "title": "Xin thêm giờ",
        "heading": "Em muốn xin thêm 15 phút sử dụng máy.",
        "placeholder": "Ví dụ: em còn làm bài tập máy tính...",
        "default_value": "15m",
        "default_reason": "Xin thêm 15 phút để hoàn thành bài học",
    },
    "false_positive": {
        "title": "Báo trang bị chặn nhầm",
        "heading": "Em nghĩ trang web hoặc ứng dụng này bị chặn nhầm.",
        "placeholder": "Ví dụ: trang giáo dục môn tiếng Việt...",
        "default_value": "app_or_domain",
        "default_reason": "Báo chặn nhầm từ máy trẻ em",
    },
}

PRIVACY_SUMMARY_TEXT = (
    "Ứng dụng này ghi nhận:\n"
    "- Thời lượng sử dụng từng ứng dụng (phút)\n"
    "- Tên ứng dụng đang dùng\n"
    "- Tên miền cơ bản khi truy cập web (ví dụ: truonghoc.edu.vn)\n"
    "- Thời điểm bắt đầu và kết thúc\n\n"
    "Ứng dụng này KHÔNG:\n"
    "- Chụp ảnh màn hình hay ghi phím gõ\n"
    "- Ghi âm giọng nói hay bật camera\n"
    "- Lưu đường dẫn URL đầy đủ hoặc nội dung tin nhắn/tài liệu\n\n"
    "Các trang giáo dục (*.edu.vn), tổng đài 111 (tongdai111.vn) và\n"
    "dịch vụ khẩn cấp luôn được phép truy cập."
)


class WarningTracker:
    """Tracks remaining-time warning thresholds (10, 5, 1 min) with auto-reset on bonus time."""

    def __init__(self, thresholds: Optional[Iterable[int]] = None) -> None:
        raw = list(thresholds) if thresholds is not None else list(WARNING_THRESHOLDS)
        self.thresholds: Tuple[int, ...] = tuple(sorted((int(t) for t in raw if int(t) > 0), reverse=True))
        self._warned: set[int] = set()
        self._last_remaining: Optional[int] = None

    def check(self, remaining_minutes: int) -> List[int]:
        """Return warning thresholds crossed for the first time at `remaining_minutes`.

        If remaining time increases (e.g., parent granted bonus minutes), any previously
        fired thresholds at or below the new remaining time are cleared so they can
        trigger again as time counts back down.
        """
        remaining = int(remaining_minutes)
        if self._last_remaining is not None and remaining > self._last_remaining:
            self._warned = {t for t in self._warned if t > remaining}

        self._last_remaining = remaining
        if remaining <= 0:
            return []

        newly_triggered: List[int] = []
        for threshold in self.thresholds:
            if remaining <= threshold and threshold not in self._warned:
                self._warned.add(threshold)
                newly_triggered.append(threshold)
        return newly_triggered

    def reset(self) -> None:
        """Clear all recorded warning states."""
        self._warned.clear()
        self._last_remaining = None

    @property
    def warned_thresholds(self) -> frozenset[int]:
        return frozenset(self._warned)

    @property
    def last_remaining(self) -> Optional[int]:
        return self._last_remaining


def validate_request_reason(
    raw_reason: Optional[str],
    *,
    placeholder: str = "",
    max_length: int = 500,
) -> Tuple[bool, str, Optional[str]]:
    """Validate child access-request reason text (non-empty, non-placeholder, bounded length)."""
    cleaned = (raw_reason or "").strip()
    if not cleaned or (placeholder and cleaned.lower() == placeholder.strip().lower()):
        return False, "", "Vui lòng nhập lý do trước khi gửi."
    if len(cleaned) > max_length:
        return False, "", f"Lý do không được vượt quá {max_length} ký tự."
    return True, cleaned, None


def prompt_request_reason(
    request_type: str,
    *,
    headless: Optional[bool] = None,
) -> Optional[Tuple[str, str]]:
    """Prompt the user via Tkinter for a non-empty reason (with safe headless fallback).

    Returns `(requested_value, reason)` on submit, or `None` if the user cancelled.
    """
    if request_type not in REQUEST_DIALOG_CONFIG:
        raise ValueError(f"Unsupported request_type: {request_type}")

    cfg = REQUEST_DIALOG_CONFIG[request_type]
    is_headless = headless if headless is not None else bool(os.getenv("PYTEST_CURRENT_TEST"))
    if is_headless:
        return cfg["default_value"], cfg["default_reason"]

    try:
        import tkinter as tk
        from tkinter import messagebox, ttk

        root = tk.Tk()
    except Exception as error:
        logger.info("Tkinter dialog unavailable (%s); using headless default reason", error)
        return cfg["default_value"], cfg["default_reason"]

    result: Dict[str, Optional[Tuple[str, str]]] = {"value": None}
    placeholder = cfg["placeholder"]

    try:
        root.title(f"OpenGuard Kids — {cfg['title']}")
        root.resizable(False, False)
        root.configure(bg="#eef6ff")

        frame = ttk.Frame(root, padding=20)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            frame,
            text=cfg["heading"],
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w", pady=(0, 10))

        target_entry = None
        if request_type == "false_positive":
            ttk.Label(
                frame,
                text="Tên miền hoặc ứng dụng (tùy chọn):",
                font=("Segoe UI", 10),
            ).pack(anchor="w")
            target_entry = ttk.Entry(frame, width=42, font=("Segoe UI", 10))
            target_entry.pack(fill=tk.X, pady=(4, 10))

        ttk.Label(
            frame,
            text="Lý do (bắt buộc):",
            font=("Segoe UI", 10),
        ).pack(anchor="w")

        reason_entry = tk.Text(frame, width=42, height=4, font=("Segoe UI", 10))
        reason_entry.pack(fill=tk.X, pady=(4, 4))
        reason_entry.insert("1.0", placeholder)
        reason_entry.configure(fg="#666666")

        def _on_focus_in(_event) -> None:
            if reason_entry.get("1.0", "end-1c") == placeholder:
                reason_entry.delete("1.0", tk.END)
                reason_entry.configure(fg="#000000")

        def _on_focus_out(_event) -> None:
            if not reason_entry.get("1.0", "end-1c").strip():
                reason_entry.insert("1.0", placeholder)
                reason_entry.configure(fg="#666666")

        reason_entry.bind("<FocusIn>", _on_focus_in)
        reason_entry.bind("<FocusOut>", _on_focus_out)

        button_frame = ttk.Frame(frame)
        button_frame.pack(anchor="e", pady=(12, 0))

        def _on_submit() -> None:
            raw_reason = reason_entry.get("1.0", "end-1c")
            valid, cleaned_reason, err_msg = validate_request_reason(
                raw_reason,
                placeholder=placeholder,
            )
            if not valid:
                messagebox.showwarning(
                    "Chưa nhập lý do",
                    err_msg or "Vui lòng nhập lý do trước khi gửi.",
                    parent=root,
                )
                return

            requested_value = cfg["default_value"]
            if target_entry is not None:
                entered_target = target_entry.get().strip()
                if entered_target:
                    requested_value = entered_target

            result["value"] = (requested_value, cleaned_reason)
            root.destroy()

        ttk.Button(button_frame, text="Gửi yêu cầu", command=_on_submit).pack(
            side=tk.RIGHT, padx=(6, 0)
        )
        ttk.Button(button_frame, text="Đóng", command=root.destroy).pack(side=tk.RIGHT)

        reason_entry.focus_set()
        root.mainloop()
    except Exception as error:
        logger.warning("Failed to render Tkinter request dialog: %s", error)
        try:
            root.destroy()
        except Exception:
            pass
        return cfg["default_value"], cfg["default_reason"]

    return result["value"]


@dataclass(frozen=True)
class TrayStatusSnapshot:
    """Immutable status snapshot displayed in the Windows System Tray."""

    paired: bool = False
    online: bool = False
    state: str = "active"
    used_minutes: int = 0
    quota_minutes: int = 0
    remaining_minutes: int = 0
    is_locked: bool = False
    lock_message: Optional[str] = None
    paused_until: Optional[datetime] = None
    policy_name: str = ""
    dns_proxy_active: bool = False

    def format_tooltip(self) -> str:
        """Render concise tray tooltip text."""
        if self.is_locked:
            return "OpenGuard Kids — Đang khóa"
        if not self.paired:
            return "OpenGuard Kids — Chưa ghép nối"
        if self.quota_minutes > 0:
            return (
                f"OpenGuard Kids — Còn {max(0, self.remaining_minutes)}/"
                f"{self.quota_minutes} phút"
            )
        return f"OpenGuard Kids — Trạng thái: {self.state}"

    def format_summary(self) -> str:
        """Render multi-line Vietnamese status summary for child/parent dialog."""
        lines = [
            f"Ghép nối: {'Đã ghép nối' if self.paired else 'Chưa ghép nối'}",
            f"Kết nối server: {'Online' if self.online else 'Offline (dùng cache cục bộ)'}",
            f"Trạng thái máy: {self.state}",
            f"Policy: {self.policy_name or 'Chưa có'}",
            f"Thời gian hôm nay: {self.used_minutes} / {self.quota_minutes} phút "
            f"(còn {max(0, self.remaining_minutes)} phút)",
            f"DNS Proxy: {'Đang bật' if self.dns_proxy_active else 'Tắt'}",
        ]
        if self.is_locked:
            lines.append(f"Khóa thiết bị: CÓ ({self.lock_message or 'Theo lệnh phụ huynh'})")
        if self.paused_until is not None:
            lines.append(f"Tạm dừng đến: {self.paused_until.strftime('%H:%M')}")
        return "\n".join(lines)


class NotificationDispatcher:
    """Dispatches user-facing Windows notifications with callback support for tests."""

    def __init__(
        self,
        *,
        sink: Optional[Callable[[str, str], None]] = None,
    ):
        self._sink = sink
        self.history: List[Tuple[str, str]] = []

    def notify(self, title: str, message: str) -> None:
        self.history.append((title, message))
        logger.info("Notification [%s]: %s", title, message)
        if self._sink is not None:
            try:
                self._sink(title, message)
            except Exception as error:
                logger.warning("Notification sink error: %s", error)

    def notify_warning(self, remaining_minutes: int) -> None:
        self.notify(
            "OpenGuard Kids — Cảnh báo thời gian",
            f"Bạn còn khoảng {remaining_minutes} phút sử dụng máy tính hôm nay.",
        )

    def notify_quota_reached(self) -> None:
        self.notify(
            "OpenGuard Kids — Hết thời gian hôm nay",
            "Đã hết hạn mức thời gian trong ngày. Bạn có 60 giây ân hạn để lưu bài.",
        )

    def notify_app_blocked(self, app_name: str, reason: str) -> None:
        self.notify(
            "OpenGuard Kids — Đã chặn ứng dụng",
            f"Ứng dụng {app_name} đã bị đóng ({reason}).",
        )

    def notify_domain_blocked(self, domain: str) -> None:
        self.notify(
            "OpenGuard Kids — Đã chặn trang web",
            f"Tên miền {domain} nằm trong danh sách bị chặn.",
        )

    def notify_device_locked(self, message: Optional[str] = None) -> None:
        self.notify(
            "OpenGuard Kids — Thiết bị đang khóa",
            message or "Phụ huynh đã tạm khóa thiết bị này.",
        )

    def notify_eye_break(
        self,
        interval_minutes: int = 20,
        break_seconds: int = 20,
    ) -> None:
        """Dispatch a gentle non-blocking 20-20-20 eye-break reminder."""
        self.notify(
            "OpenGuard Kids — Nghỉ mắt 20-20-20",
            (
                f"Bé đã dùng máy {interval_minutes} phút rồi! "
                f"Hãy nhìn xa 6 mét trong {break_seconds} giây để bảo vệ mắt nhé!"
            ),
        )

    def notify_access_request_resolved(
        self,
        request_type_label: str,
        status: str,
        parent_reply: Optional[str] = None,
    ) -> None:
        """Notify the child that a submitted access request was approved/rejected."""
        if status == "approved":
            title = "OpenGuard Kids — Yêu cầu đã được đồng ý"
            message = f"Yêu cầu {request_type_label} của bạn đã được Bố/Mẹ đồng ý."
        else:
            title = "OpenGuard Kids — Yêu cầu đã bị từ chối"
            message = f"Yêu cầu {request_type_label} của bạn đã được Bố/Mẹ từ chối."
        if parent_reply:
            message += f" Phản hồi: {parent_reply}"
        self.notify(title, message)


def _create_shield_icon_image():
    """Generate a simple 64x64 shield icon image without external asset files."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.polygon(
        [(32, 4), (56, 14), (52, 40), (32, 60), (12, 40), (8, 14)],
        fill=(37, 99, 235, 255),
        outline=(255, 255, 255, 255),
    )
    draw.line([(22, 32), (30, 40), (44, 22)], fill=(255, 255, 255, 255), width=5)
    return img


class AgentTrayApp:
    """System Tray icon controller for Windows Agent (optional pystray GUI)."""

    def __init__(
        self,
        *,
        status_provider: Callable[[], TrayStatusSnapshot],
        on_open_window: Optional[Callable[[], None]] = None,
        on_request_extra_time: Optional[Callable[[str, str], None]] = None,
        on_report_false_positive: Optional[Callable[[str, str], None]] = None,
        on_repair: Optional[Callable[[], None]] = None,
        on_quit: Optional[Callable[[], None]] = None,
        dispatcher: Optional[NotificationDispatcher] = None,
        reason_prompt: Optional[Callable[[str], Optional[Tuple[str, str]]]] = None,
        warning_tracker: Optional[WarningTracker] = None,
        companion_ui: Optional[Any] = None,
    ):
        self.status_provider = status_provider
        self.on_open_window = on_open_window
        self.on_request_extra_time = on_request_extra_time
        self.on_report_false_positive = on_report_false_positive
        self.on_repair = on_repair
        self.on_quit = on_quit
        self._reason_prompt = reason_prompt
        self.warning_tracker = warning_tracker or WarningTracker()
        self.companion_ui = companion_ui
        self._icon = None
        self._thread: Optional[threading.Thread] = None
        self.dispatcher = dispatcher or NotificationDispatcher(sink=self._tray_notify)

    def _tray_notify(self, title: str, message: str) -> None:
        if self._icon is not None:
            try:
                self._icon.notify(message, title)
            except Exception as error:
                logger.debug("Tray balloon notify unavailable: %s", error)

    def check_and_notify_warnings(self, remaining_minutes: int) -> List[int]:
        """Evaluate warning thresholds (10/5/1 min) and dispatch notifications once per cycle."""
        newly = self.warning_tracker.check(remaining_minutes)
        for threshold in newly:
            self.dispatcher.notify_warning(threshold)
        return newly

    def start(self) -> bool:
        """Start the tray icon, failing closed (and stopping the agent) if the
        mandatory visible indicator cannot be displayed.

        Returns True only when the icon is running. On any failure (missing
        dependencies, icon creation, thread startup, or a runtime error in the
        icon thread) the agent's ``on_quit`` callback is invoked so the caller
        stops instead of silently falling back to hidden/background monitoring.
        """
        if not HAS_PYSTRAY:
            logger.warning(
                "pystray/Pillow not installed; the Agent cannot display the mandatory tray icon"
            )
            if self.on_quit:
                self.on_quit()
            return False

        try:
            snapshot = self.status_provider()
            menu_items = [
                pystray.MenuItem(
                    "Mở cửa sổ Guardy",
                    self._handle_open_window,
                    default=True,
                ),
                pystray.MenuItem(
                    lambda _item: self.status_provider().format_tooltip(),
                    self._show_status_dialog,
                ),
                pystray.MenuItem("Xin thêm 15 phút", self._handle_extra_time),
                pystray.MenuItem("Báo chặn nhầm", self._handle_false_positive),
                pystray.MenuItem("Ứng dụng này ghi nhận gì?", self._show_privacy_dialog),
            ]
            if self.on_repair is not None:
                menu_items.append(
                    pystray.MenuItem("🔄 Ghép lại thiết bị", self._handle_repair)
                )
            menu = pystray.Menu(*menu_items)
            self._icon = pystray.Icon(
                "OpenGuardKidsAgent",
                _create_shield_icon_image(),
                snapshot.format_tooltip(),
                menu,
            )
        except Exception as error:
            logger.error("Failed to create tray icon: %s", error)
            self._icon = None
            if self.on_quit:
                self.on_quit()
            return False

        def _run() -> None:
            try:
                self._icon.run()
            except Exception as error:
                logger.error("Tray runtime error: %s", error)
                if self.on_quit:
                    self.on_quit()

        try:
            self._thread = threading.Thread(target=_run, daemon=True)
            self._thread.start()
        except Exception as error:
            logger.error("Failed to start tray thread: %s", error)
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
            self._thread = None
            if self.on_quit:
                self.on_quit()
            return False
        self.dispatcher.notify(
            "OpenGuard Kids — Agent đã khởi động",
            "Ứng dụng hỗ trợ đang chạy. Con có thể xem thời gian và yêu cầu thay đổi từ Bố/Mẹ.",
        )
        logger.info("System Tray UI started")
        return True

    def stop(self) -> None:
        """Stop the tray icon/thread. Idempotent and safe to call multiple times."""
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
        self._thread = None

    @property
    def is_running(self) -> bool:
        return self._icon is not None and self._thread is not None and self._thread.is_alive()

    def _has_live_companion_gui(self) -> bool:
        return bool(
            self.companion_ui is not None
            and getattr(self.companion_ui, "is_running", False)
            and not getattr(self.companion_ui, "headless", True)
        )

    def _handle_open_window(self, _icon=None, _item=None) -> None:
        if self.on_open_window is not None:
            self.on_open_window()
        elif self._has_live_companion_gui():
            self.companion_ui.show_main_window()
        else:
            self._show_status_dialog(_icon, _item)

    def _show_status_dialog(self, _icon=None, _item=None) -> None:
        if self._has_live_companion_gui():
            self.companion_ui.show_main_window()
            return
        summary = self.status_provider().format_summary()
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showinfo("OpenGuard Kids — Trạng thái", summary)
            root.destroy()
        except Exception:
            print("\n--- OpenGuard Kids Status ---\n" + summary + "\n")

    def _show_privacy_dialog(self, _icon=None, _item=None) -> None:
        if os.getenv("PYTEST_CURRENT_TEST"):
            print("\n--- OpenGuard Kids Privacy ---\n" + PRIVACY_SUMMARY_TEXT + "\n")
            return
        if self._has_live_companion_gui():
            self.companion_ui.open_privacy_dialog()
            return
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showinfo("OpenGuard Kids — Minh bạch dữ liệu", PRIVACY_SUMMARY_TEXT)
            root.destroy()
        except Exception:
            print("\n--- OpenGuard Kids Privacy ---\n" + PRIVACY_SUMMARY_TEXT + "\n")

    def _collect_request_input(self, request_type: str) -> Optional[Tuple[str, str]]:
        cfg = REQUEST_DIALOG_CONFIG[request_type]
        if self._reason_prompt is not None:
            prompted = self._reason_prompt(request_type)
            if prompted is None:
                return None
            raw_value, raw_reason = prompted
            valid, cleaned_reason, _err = validate_request_reason(
                raw_reason,
                placeholder=cfg["placeholder"],
            )
            if not valid:
                return None
            requested_value = (raw_value or "").strip() or cfg["default_value"]
            return requested_value, cleaned_reason

        return prompt_request_reason(request_type)

    def _handle_extra_time(self, _icon=None, _item=None) -> None:
        if not self.on_request_extra_time:
            return
        if self._reason_prompt is None and self._has_live_companion_gui():
            self.companion_ui.open_extra_time_dialog()
            return
        collected = self._collect_request_input("extra_time")
        if collected is None:
            return
        requested_value, reason = collected
        self.on_request_extra_time(requested_value, reason)
        self.dispatcher.notify(
            "OpenGuard Kids",
            "Đã gửi yêu cầu xin thêm 15 phút tới phụ huynh.",
        )

    def _handle_false_positive(self, _icon=None, _item=None) -> None:
        if not self.on_report_false_positive:
            return
        if self._reason_prompt is None and self._has_live_companion_gui():
            self.companion_ui.open_false_positive_dialog()
            return
        collected = self._collect_request_input("false_positive")
        if collected is None:
            return
        requested_value, reason = collected
        self.on_report_false_positive(requested_value, reason)
        self.dispatcher.notify(
            "OpenGuard Kids",
            "Đã gửi báo cáo chặn nhầm tới phụ huynh.",
        )

    def _handle_repair(self, _icon=None, _item=None) -> None:
        if self.on_repair is not None:
            self.on_repair()

    def _handle_quit(self, _icon=None, _item=None) -> None:
        self.stop()
        if self.on_quit:
            self.on_quit()
