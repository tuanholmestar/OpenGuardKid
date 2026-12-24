"""Windows System Tray UI and toast notification manager for OpenGuard Kids Agent."""

import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, List, Optional, Tuple

from agent.core.logging import get_logger

logger = get_logger("tray_app")

try:
    import pystray  # type: ignore
    from PIL import Image, ImageDraw  # type: ignore

    HAS_PYSTRAY = True
except ImportError:
    HAS_PYSTRAY = False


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
        on_request_extra_time: Optional[Callable[[str, str], None]] = None,
        on_report_false_positive: Optional[Callable[[str, str], None]] = None,
        on_quit: Optional[Callable[[], None]] = None,
        dispatcher: Optional[NotificationDispatcher] = None,
    ):
        self.status_provider = status_provider
        self.on_request_extra_time = on_request_extra_time
        self.on_report_false_positive = on_report_false_positive
        self.on_quit = on_quit
        self._icon = None
        self._thread: Optional[threading.Thread] = None
        self.dispatcher = dispatcher or NotificationDispatcher(sink=self._tray_notify)

    def _tray_notify(self, title: str, message: str) -> None:
        if self._icon is not None:
            try:
                self._icon.notify(message, title)
            except Exception as error:
                logger.debug("Tray balloon notify unavailable: %s", error)

    def start(self) -> bool:
        """Start the Windows System Tray icon in a background daemon thread."""
        if not HAS_PYSTRAY:
            logger.info("pystray/Pillow not installed; Tray UI running in headless notification mode")
            return False

        snapshot = self.status_provider()
        menu = pystray.Menu(
            pystray.MenuItem(
                lambda _item: self.status_provider().format_tooltip(),
                self._show_status_dialog,
                default=True,
            ),
            pystray.MenuItem("Xin thêm 15 phút", self._handle_extra_time),
            pystray.MenuItem("Báo chặn nhầm", self._handle_false_positive),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Ẩn biểu tượng khay", self._handle_quit),
        )
        self._icon = pystray.Icon(
            "OpenGuardKidsAgent",
            _create_shield_icon_image(),
            snapshot.format_tooltip(),
            menu,
        )
        self._thread = threading.Thread(target=self._icon.run, daemon=True)
        self._thread.start()
        logger.info("System Tray UI started")
        return True

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None

    def _show_status_dialog(self, _icon=None, _item=None) -> None:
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

    def _handle_extra_time(self, _icon=None, _item=None) -> None:
        if self.on_request_extra_time:
            self.on_request_extra_time("15m", "Xin thêm 15 phút để hoàn thành bài học")
            self.dispatcher.notify(
                "OpenGuard Kids",
                "Đã gửi yêu cầu xin thêm 15 phút tới phụ huynh.",
            )

    def _handle_false_positive(self, _icon=None, _item=None) -> None:
        if self.on_report_false_positive:
            self.on_report_false_positive("app_or_domain", "Báo chặn nhầm từ máy trẻ em")
            self.dispatcher.notify(
                "OpenGuard Kids",
                "Đã gửi báo cáo chặn nhầm tới phụ huynh.",
            )

    def _handle_quit(self, _icon=None, _item=None) -> None:
        self.stop()
        if self.on_quit:
            self.on_quit()
