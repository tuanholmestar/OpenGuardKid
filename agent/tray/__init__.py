"""OpenGuard Kids - Desktop Tray UI (Thành viên 1 - Agent).

Module hiển thị biểu tượng khay hệ thống (system tray) cho máy tính trẻ em,
cung cấp thời gian còn lại, yêu cầu thêm giờ, báo chặn nhầm và thông báo
minh bạch về dữ liệu được ghi nhận.

Chế độ mock (TRAY_USE_MOCK=true) cho phép chạy độc lập trên Linux Mint
không cần Windows Service thật.
"""

__all__ = [
    "ipc_client",
    "warning_logic",
    "dialogs",
    "main",
]

__version__ = "1.0.0"
