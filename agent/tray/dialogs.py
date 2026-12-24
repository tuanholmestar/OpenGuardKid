"""Hộp thoại GUI (tkinter) cho Tray UI.

Tất cả dialog dùng tkinter.Toplevel, hiển thị tiếng Việt có dấu,
thân thiện với học sinh tiểu học. Gọi từ main thread thông qua
root.after(...) để tránh lỗi đa luồng tkinter.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

# --------------------------------------------------------------------------- #
# NT3: Hộp thoại yêu cầu (xin thêm giờ / báo chặn nhầm)
# --------------------------------------------------------------------------- #

REQUEST_TITLES = {
    "extra_time": "Xin thêm giờ",
    "false_positive": "Báo trang bị chặn nhầm",
}

REQUEST_LABELS = {
    "extra_time": "Em muốn xin thêm giờ sử dụng máy.",
    "false_positive": "Em nghĩ trang này bị chặn nhầm.",
}

REASON_PLACEHOLDER = {
    "extra_time": "Ví dụ: em còn làm bài tập máy tính...",
    "false_positive": "Ví dụ: trang giáo dục môn tiếng Việt...",
}


def open_request_dialog(
    parent: tk.Tk | tk.Toplevel | None,
    req_type: str,
    on_submit=None,
) -> None:
    """Mở hộp thoại NT3 cho trẻ em yêu cầu thêm giờ hoặc báo chặn nhầm.

    Args:
        parent: Cửa sổ cha của tkinter.
        req_type: 'extra_time' hoặc 'false_positive'.
        on_submit: Callback được gọi với (req_type, reason, domain_or_app)
                   khi gửi thành công. Nếu None, chỉ hiện thông báo thành công.
    """
    if req_type not in REQUEST_TITLES:
        raise ValueError("req_type phải là 'extra_time' hoặc 'false_positive'")

    dialog = tk.Toplevel(parent)
    dialog.title(REQUEST_TITLES[req_type])
    dialog.resizable(False, False)
    dialog.transient(parent)
    dialog.grab_set()

    # Tùy chỉnh màu sắc thân thiện.
    dialog.configure(bg="#eef6ff")

    frame = ttk.Frame(dialog, padding=20)
    frame.pack(fill=tk.BOTH, expand=True)

    ttk.Label(
        frame,
        text=REQUEST_LABELS[req_type],
        font=("Segoe UI", 11, "bold"),
        foreground="#1f4e79",
        background="#eef6ff",
    ).pack(anchor="w", pady=(0, 8))

    ttk.Label(
        frame,
        text="Lý do (bắt buộc):",
        font=("Segoe UI", 10),
        background="#eef6ff",
    ).pack(anchor="w")

    reason_entry = tk.Text(frame, width=40, height=4, font=("Segoe UI", 10))
    reason_entry.pack(fill=tk.X, pady=(4, 2))
    reason_entry.insert("1.0", REASON_PLACEHOLDER[req_type])
    reason_entry.configure(fg="#666666")

    def _on_focus_in(event: tk.Event) -> None:
        if reason_entry.get("1.0", "end-1c") == REASON_PLACEHOLDER[req_type]:
            reason_entry.delete("1.0", tk.END)
            reason_entry.configure(fg="#000000")

    def _on_focus_out(event: tk.Event) -> None:
        if not reason_entry.get("1.0", "end-1c").strip():
            reason_entry.insert("1.0", REASON_PLACEHOLDER[req_type])
            reason_entry.configure(fg="#666666")

    reason_entry.bind("<FocusIn>", _on_focus_in)
    reason_entry.bind("<FocusOut>", _on_focus_out)

    button_frame = ttk.Frame(frame)
    button_frame.pack(anchor="e", pady=(12, 0))

    def _do_send() -> None:
        reason = reason_entry.get("1.0", "end-1c").strip()
        if not reason or reason == REASON_PLACEHOLDER[req_type]:
            messagebox.showwarning(
                "Chưa nhập lý do",
                "Vui lòng nhập lý do trước khi gửi, em ơi!",
                parent=dialog,
            )
            return
        if on_submit:
            try:
                on_submit(req_type, reason)
                dialog.destroy()
            except Exception as exc:  # pragma: no cover - runtime UI
                messagebox.showerror(
                    "Gửi không thành công",
                    str(exc),
                    parent=dialog,
                )
        else:
            messagebox.showinfo(
                "Đã gửi",
                "Phụ huynh sẽ nhận yêu cầu của em sớm nhất!",
                parent=dialog,
            )
            dialog.destroy()

    ttk.Button(button_frame, text="Gửi yêu cầu", command=_do_send).pack(
        side=tk.RIGHT, padx=(6, 0)
    )
    ttk.Button(button_frame, text="Đóng", command=dialog.destroy).pack(side=tk.RIGHT)

    # Đặt focus vào ô nhập lý do.
    reason_entry.focus_set()
    dialog.wait_window(dialog)


# --------------------------------------------------------------------------- #
# Minh bạch: Ứ dụng này ghi nhận gì về em?
# --------------------------------------------------------------------------- #

PRIVACY_TEXT = (
    "Ứng dụng này ghi nhận:\n"
    "✔ Thời lượng em sử dụng từng ứng dụng (phút)\n"
    "✔ Tên ứng dụng (ví dụ: Trình vẽ, Trình duyệt)\n"
    "✔ Tên miền cấp 2 em truy cập (ví dụ: truongthpt.edu.vn)\n"
    "✔ Thời điểm bắt đầu và kết thúc\n\n"
    "Ứng dụng này KHÔNG:\n"
    "✖ Chụp ảnh màn hình\n"
    "✖ Ghi âm giọng nói\n"
    "✖ Bật camera\n"
    "✖ Đọc mật khẩu của em\n"
    "✖ Lưu địa chỉ trang web đầy đủ (URL)\n"
    "✖ Thu thập nội dung tin nhắn, email, tài liệu\n\n"
    "Tất cả chỉ để phụ huynh giúp em quản lý thời gian học tập và chơi game.\n"
)


def open_privacy_dialog(parent: tk.Tk | tk.Toplevel | None) -> None:
    """Hộp thoại minh bạch: 'Ứng dụng này ghi nhận gì về em?'."""
    dialog = tk.Toplevel(parent)
    dialog.title("Ứng dụng này ghi nhận gì về em?")
    dialog.resizable(False, False)
    dialog.transient(parent)
    dialog.grab_set()
    dialog.configure(bg="#f0fdf4")

    frame = ttk.Frame(dialog, padding=24)
    frame.pack(fill=tk.BOTH, expand=True)

    ttk.Label(
        frame,
        text="Minh bạch dữ liệu",
        font=("Segoe UI", 12, "bold"),
        foreground="#166534",
        background="#f0fdf4",
    ).pack(anchor="w", pady=(0, 10))

    text_widget = tk.Text(
        frame,
        width=52,
        height=14,
        font=("Segoe UI", 10),
        wrap=tk.WORD,
        bg="#ffffff",
        relief=tk.FLAT,
        padx=10,
        pady=10,
    )
    text_widget.insert("1.0", PRIVACY_TEXT)
    text_widget.configure(state="disabled")
    text_widget.pack(fill=tk.BOTH, expand=True, pady=(0, 12))

    ttk.Button(frame, text="Đã hiểu", command=dialog.destroy).pack(anchor="e")
    dialog.wait_window(dialog)


# --------------------------------------------------------------------------- #
# NT4 & NT6: Popup bị chặn / khóa máy
# --------------------------------------------------------------------------- #

EXEMPT_DOMAINS = [
    "Cổng thông tin trường học (*.edu.vn)",
    "Tổng đài Quốc gia bảo vệ trẻ em 111 (tongdai111.vn)",
    "Dịch vụ cứu hộ khẩn cấp",
]

BLOCK_MESSAGE_TEMPLATE = (
    "{reason}\n\n"
    "Lý do: Phụ huynh đã đặt quy tắc chặn.\n\n"
    "Các trang sau luôn được phép (không bao giờ chặn):\n"
    "{exempt_list}\n\n"
    "Nếu em nghĩ đây là chặn nhầm, hãy nhấn 'Báo trang bị chặn nhầm'."
)


def show_block_or_lock_popup(
    parent: tk.Tk | tk.Toplevel | None,
    reason: str,
    is_lock: bool = False,
    exempt_domains: Optional[list[str]] = None,
) -> None:
    """Hiển thị popup báo lý do chặn ứng dụng/miền hoặc khóa máy (NT4 & NT6).

    Args:
        parent: Cửa sổ cha tkinter.
        reason: Lý do chặn/khóa (ví dụ: "Đã hết giờ hôm nay").
        is_lock: True nếu máy đang bị khóa hoàn toàn.
        exempt_domains: Danh sách miễn chặn vĩnh viễn. Nếu None dùng mặc định.
    """
    title = "Máy bị khóa" if is_lock else "Ứ dụng bị chặn"
    action_word = "khóa" if is_lock else "chặn"

    exempt_list = exempt_domains or EXEMPT_DOMAINS
    exempt_block = "\n".join(f"• {item}" for item in exempt_list)

    message = BLOCK_MESSAGE_TEMPLATE.format(
        reason=f"Máy của em đang bị {action_word}: {reason}"
        if is_lock
        else f"{reason}",
        exempt_list=exempt_block,
    )

    dialog = tk.Toplevel(parent)
    dialog.title(title)
    dialog.resizable(False, False)
    dialog.transient(parent)
    dialog.grab_set()
    dialog.configure(bg="#fdecea")

    frame = ttk.Frame(dialog, padding=24)
    frame.pack(fill=tk.BOTH, expand=True)

    icon_label = ttk.Label(
        frame,
        text="🔒" if is_lock else "🚫",
        font=("Segoe UI", 24),
        background="#fdecea",
    )
    icon_label.pack(anchor="w", pady=(0, 12))

    ttk.Label(
        frame,
        text=title.upper(),
        font=("Segoe UI", 13, "bold"),
        foreground="#991b1b",
        background="#fdecea",
    ).pack(anchor="w", pady=(0, 8))

    text_widget = tk.Text(
        frame,
        width=52,
        height=10,
        font=("Segoe UI", 10),
        wrap=tk.WORD,
        bg="#ffffff",
        relief=tk.FLAT,
        padx=10,
        pady=10,
    )
    text_widget.insert("1.0", message)
    text_widget.configure(state="disabled")
    text_widget.pack(fill=tk.BOTH, expand=True, pady=(0, 12))

    ttk.Button(frame, text="Đóng", command=dialog.destroy).pack(anchor="e")
    dialog.wait_window(dialog)
