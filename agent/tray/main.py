"""Điểm khởi chạy Tray UI (system tray icon) cho máy tính trẻ em.

Kiến trúc an toàn đa luồng:
    - Main thread: tkinter (root.withdraw()) + root.mainloop()
    - Daemon thread 1: pystray.Icon.run()
    - Daemon thread 2: vòng lặp polling get_status() mỗi 10 giây
    - Giao tiếp UI: queue.Queue + root.after(200, ...)

Chế độ mock (TRAY_USE_MOCK=true) chạy độc lập trên Linux Mint.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
import tkinter as tk
from typing import Any, Callable, Dict, Optional

try:
    import pystray
    from PIL import Image, ImageDraw
    from pystray import MenuItem as Item
    HAS_PYSTRAY = True
except ImportError:
    pystray = None  # type: ignore
    Image = None  # type: ignore
    ImageDraw = None  # type: ignore
    Item = None  # type: ignore
    HAS_PYSTRAY = False

# Hỗ trợ cả hai cách chạy:
#   1. python3 -m agent.tray.main   (package import, relative import hoạt động)
#   2. python3 agent/tray/main.py   (chạy trực tiếp, __package__ = None)
if __package__ in (None, ""):
    _ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
    from agent.tray.dialogs import (
        open_privacy_dialog,
        open_request_dialog,
        show_block_or_lock_popup,
    )
    from agent.tray.ipc_client import LocalIPCClient
    from agent.tray.warning_logic import WARNING_THRESHOLDS, WarningTracker
else:
    from .dialogs import (
        open_privacy_dialog,
        open_request_dialog,
        show_block_or_lock_popup,
    )
    from .ipc_client import LocalIPCClient
    from .warning_logic import WARNING_THRESHOLDS, WarningTracker

TRAY_USE_MOCK = os.getenv("TRAY_USE_MOCK", "false").lower() == "true"

POLL_INTERVAL_SECONDS = 10
QUEUE_POLL_MS = 200

ICON_SIZE = 64
ICON_COLOR = "#4f46e5"
ICON_BG_COLOR = "#ffffff"


class TrayApp:
    """Ứng dụng khay hệ thống chính."""

    def __init__(self) -> None:
        self.client = LocalIPCClient()
        self.tracker = WarningTracker()

        # Giao tiếp giữa daemon thread và tkinter main thread.
        self.ui_queue: "queue.Queue[tuple[str, Any]]" = queue.Queue()

        # Trạng thái hiển thị.
        self.remaining_minutes: int = 0
        self.daily_limit_minutes: int = 0
        self.locked: bool = False
        self.lock_reason: str = ""
        self.parent_message: str = ""

        # Tkinter (main thread).
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("OGK - Trợ lý học sinh")

        # pystray icon (chạy trên daemon thread riêng).
        self.icon = self._build_icon()

        # Cờ điều khiển vòng lặp polling.
        self._running = False

    # ------------------------------------------------------------------ #
    # Icon & menu
    # ------------------------------------------------------------------ #

    @staticmethod
    def _draw_icon() -> Image.Image:
        """Vẽ icon 64x64 sắc nét bằng Pillow, không phụ thuộc file ảnh ngoài."""
        img = Image.new("RGBA", (ICON_SIZE, ICON_SIZE), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        # Nền tròn màu xanh tím.
        margin = 4
        draw.ellipse(
            [margin, margin, ICON_SIZE - margin, ICON_SIZE - margin],
            fill=ICON_COLOR,
        )

        # Chữ "OGK" đơn giản bằng hai đường thẳng và một chấm.
        cx = cy = ICON_SIZE // 2
        draw.line(
            [cx - 14, cy - 10, cx - 14, cy + 10],
            fill=ICON_BG_COLOR,
            width=5,
        )
        draw.line(
            [cx - 14, cy, cx + 14, cy],
            fill=ICON_BG_COLOR,
            width=5,
        )
        draw.ellipse(
            [cx + 6, cy - 6, cx + 14, cy + 2],
            fill=ICON_BG_COLOR,
        )

        return img

    def _build_icon(self) -> pystray.Icon:
        icon_image = self._draw_icon()

        menu_items = [
            Item("Thời gian còn lại: ...", self._show_remaining, enabled=False),
            pystray.Menu.SEPARATOR,
            Item("Xin thêm giờ", self._on_request_extra_time),
            Item("Em nghĩ trang này bị chặn nhầm", self._on_report_false_positive),
            Item("Ứng dụng này ghi nhận gì về em?", self._on_show_privacy),
            pystray.Menu.SEPARATOR,
        ]

        # Chỉ hiển thị mục test nội bộ khi chạy mock.
        if TRAY_USE_MOCK:
            menu_items.extend(
                [
                    Item("--- Mục test nội bộ ---", self._noop, enabled=False),
                    Item("Thử popup bị chặn", self._test_block_popup),
                    Item("Thử cảnh báo 5 phút", self._test_warning_5min),
                    Item("Giả lập lệnh khóa máy từ phụ huynh", self._test_lock),
                    pystray.Menu.SEPARATOR,
                ]
            )

        menu_items.append(Item("Thoát", self._on_exit))

        return pystray.Icon(
            "ogk-tray",
            icon=icon_image,
            title="OGK Tray",
            menu=pystray.Menu(*menu_items),
        )

    # ------------------------------------------------------------------ #
    # Menu callbacks (được gọi từ pystray thread -> chuyển sang main thread)
    # ------------------------------------------------------------------ #

    def _noop(self, _icon: pystray.Icon, _item: Item) -> None:
        pass

    def _run_on_main(self, func: Callable[[], None]) -> None:
        """Lên lịch func chạy trên tkinter main thread."""
        self.root.after(0, func)

    def _show_remaining(self) -> None:
        message = (
            f"Thời gian còn lại hôm nay: {self.remaining_minutes} phút\n"
            f"Giới hạn ngày: {self.daily_limit_minutes} phút"
        )
        tk.messagebox.showinfo("Thời gian còn lại", message, parent=self.root)

    def _on_request_extra_time(self) -> None:
        self._run_on_main(lambda: self._open_request_ui("extra_time"))

    def _on_report_false_positive(self) -> None:
        self._run_on_main(lambda: self._open_request_ui("false_positive"))

    def _open_request_ui(self, req_type: str) -> None:
        def on_submit(r_type: str, reason: str) -> None:
            try:
                self.client.send_request(r_type, reason)
                tk.messagebox.showinfo(
                    "Đã gửi",
                    "Phụ huynh sẽ xem xét yêu cầu của em sớm nhất!",
                    parent=self.root,
                )
            except Exception as exc:  # pragma: no cover - runtime UI
                tk.messagebox.showerror(
                    "Gửi không thành công",
                    str(exc),
                    parent=self.root,
                )

        open_request_dialog(self.root, req_type, on_submit=on_submit)

    def _on_show_privacy(self) -> None:
        self._run_on_main(lambda: open_privacy_dialog(self.root))

    def _test_block_popup(self) -> None:
        self._run_on_main(
            lambda: show_block_or_lock_popup(
                self.root,
                reason="Trò chơi này không nằm trong danh sách được phép.",
                is_lock=False,
            )
        )

    def _test_warning_5min(self) -> None:
        # Gây kích hoạt cảnh báo 5 phút ngay lập tức để test.
        warnings = self.tracker.check(5)
        if warnings:
            self._run_on_main(
                lambda: tk.messagebox.showwarning(
                    "Cảnh báo",
                    f"Còn {warnings[0]} phút sử dụng máy hôm nay, em ơi!",
                    parent=self.root,
                )
            )
        else:
            tk.messagebox.showinfo(
                "Kết quả",
                "Đã cảnh báo mốc này rồi trong chu kỳ hiện tại.",
                parent=self.root,
            )

    def _test_lock(self) -> None:
        self._run_on_main(
            lambda: show_block_or_lock_popup(
                self.root,
                reason="Phụ huynh đã khóa máy tạm thời.",
                is_lock=True,
            )
        )

    def _on_exit(self) -> None:
        self._running = False
        self.icon.stop()
        self.root.quit()
        self.root.destroy()

    # ------------------------------------------------------------------ #
    # Polling và cập nhật trạng thái
    # ------------------------------------------------------------------ #

    def _polling_loop(self) -> None:
        """Chạy trên daemon thread: gọi get_status() định kỳ."""
        while self._running:
            try:
                status = self.client.get_status()
                self.ui_queue.put(("status", status))
            except Exception as exc:  # noqa: BLE001
                self.ui_queue.put(("error", str(exc)))
            time.sleep(POLL_INTERVAL_SECONDS)

    def _process_ui_queue(self) -> None:
        """Chạy trên tkinter main thread qua root.after."""
        try:
            while True:
                msg_type, data = self.ui_queue.get_nowait()
                if msg_type == "status":
                    self._apply_status(data)
                elif msg_type == "error":
                    self._apply_error(data)
        except queue.Empty:
            pass
        finally:
            if self._running:
                self.root.after(QUEUE_POLL_MS, self._process_ui_queue)

    def _apply_status(self, status: Dict[str, Any]) -> None:
        self.remaining_minutes = int(status.get("remaining_minutes", 0))
        self.daily_limit_minutes = int(status.get("daily_limit_minutes", 0))
        self.locked = bool(status.get("locked", False))
        self.lock_reason = str(status.get("lock_reason", ""))
        self.parent_message = str(status.get("parent_message", ""))

        # Cập nhật tooltip của pystray (an toàn từ main thread).
        # Chỉ dùng ASCII để tránh lỗi mã hóa latin-1 trên X11/Linux.
        self.icon.title = (
            f"OGK: {self.remaining_minutes}/{self.daily_limit_minutes} min"
        )

        # Cập nhật menu item "Thời gian còn lại" (read-only).
        # pystray không cho phép thay đổi text item đơn lẻ dễ dàng;
        # ta rebuild menu đơn giản hoặc để mặc định. Ở đây chỉ cập nhật title.

        # Kiểm tra cảnh báo thời gian (10/5/1 phút).
        newly = self.tracker.check(self.remaining_minutes)
        for threshold in newly:
            self.root.after(
                0,
                lambda t=threshold: tk.messagebox.showwarning(
                    "Cảnh báo thời gian",
                    f"Còn {t} phút sử dụng máy hôm nay, em ơi!",
                    parent=self.root,
                ),
            )

        # Nếu bị khóa, hiển thị popup (chỉ một lần mỗi trạng thái).
        if self.locked and not getattr(self, "_lock_popup_shown", False):
            self._lock_popup_shown = True
            self.root.after(
                0,
                lambda: show_block_or_lock_popup(
                    self.root,
                    reason=self.lock_reason or "Phụ huynh đã khóa máy.",
                    is_lock=True,
                ),
            )
        elif not self.locked:
            self._lock_popup_shown = False

    def _apply_error(self, error_message: str) -> None:
        # Mất kết nối Service: chỉ cập nhật tooltip, không crash app.
        # Chỉ dùng ASCII để tránh lỗi mã hóa latin-1 trên X11/Linux.
        safe_msg = "".join(ch if ord(ch) < 128 else "?" for ch in error_message[:40])
        self.icon.title = f"OGK: Lost connection ({safe_msg})"

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #

    def run(self) -> None:
        """Khởi động ứng dụng. Gọi từ main thread."""
        self._running = True

        # Bắt đầu polling thread.
        poll_thread = threading.Thread(target=self._polling_loop, daemon=True)
        poll_thread.start()

        # Bắt đầu xử lý queue trên main thread.
        self.root.after(QUEUE_POLL_MS, self._process_ui_queue)

        # Chạy pystray icon trên daemon thread (tkinter giữ main thread).
        tray_thread = threading.Thread(target=self.icon.run, daemon=True)
        tray_thread.start()

        # Vòng lặp chính của tkinter (main thread).
        try:
            self.root.mainloop()
        except KeyboardInterrupt:  # pragma: no cover - runtime
            self._running = False
            self.icon.stop()


def main() -> None:
    if not HAS_PYSTRAY:
        print("pystray/Pillow chua duoc cai dat; cai dat agent/tray/requirements.txt de chay Tray UI.")
        return
    app = TrayApp()
    app.run()


if __name__ == "__main__":
    main()
