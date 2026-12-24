"""Local IPC client giữa Tray UI và Windows Service (hoặc mock).

Giao tiếp qua HTTP tới cục bộ (localhost:8765). Trong chế độ mock
(TRAY_USE_MOCK=true) không gọi mạng, trả về dữ liệu giả lập để test
độc lập trên Linux Mint.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

import requests

# Mặc định bật mock để test độc lập trên Linux Mint.
TRAY_USE_MOCK = os.getenv("TRAY_USE_MOCK", "false").lower() == "true"

# Base URL của Local IPC Service (Windows Service của TV1).
IPC_BASE_URL = os.getenv("AGENT_IPC_BASE_URL", "http://127.0.0.1:8765")

# Token bảo mật cho kết nối cục bộ.
LOCAL_TOKEN = os.getenv("AGENT_LOCAL_TOKEN", "")

# Trạng thái giả lập dùng khi TRAY_USE_MOCK=true.
MOCK_STATUS: Dict[str, Any] = {
    "remaining_minutes": 45,
    "daily_limit_minutes": 120,
    "locked": False,
    "lock_reason": "",
    "parent_message": "",
}


class LocalIPCError(Exception):
    """Ngoại lệ khi giao tiếp IPC thất bại."""


class LocalIPCClient:
    """Client gọi API cục bộ của Agent để lấy trạng thái và gửi yêu cầu trẻ em."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        local_token: Optional[str] = None,
        use_mock: Optional[bool] = None,
    ) -> None:
        self.base_url = base_url or IPC_BASE_URL
        self.local_token = local_token or LOCAL_TOKEN
        self.use_mock = TRAY_USE_MOCK if use_mock is None else use_mock
        self._session = requests.Session()
        if self.local_token:
            self._session.headers.update({"X-Local-Token": self.local_token})

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #

    def get_status(self) -> Dict[str, Any]:
        """Lấy trạng thái hiện tại từ Agent.

        Trả về dict chứa:
            remaining_minutes, daily_limit_minutes, locked,
            lock_reason, parent_message
        """
        if self.use_mock:
            return dict(MOCK_STATUS)

        try:
            resp = self._session.get(f"{self.base_url}/status", timeout=5)
            resp.raise_for_status()
            data = resp.json()
            return {
                "remaining_minutes": int(data.get("remaining_minutes", 0)),
                "daily_limit_minutes": int(data.get("daily_limit_minutes", 0)),
                "locked": bool(data.get("locked", False)),
                "lock_reason": str(data.get("lock_reason", "")),
                "parent_message": str(data.get("parent_message", "")),
            }
        except requests.RequestException as exc:  # pragma: no cover - real path
            raise LocalIPCError(f"Không lấy được trạng thái từ Agent: {exc}") from exc

    def send_request(
        self,
        req_type: str,
        reason: str,
        domain_or_app: str = "",
    ) -> Dict[str, Any]:
        """Gửi yêu cầu của trẻ em đến phụ huynh.

        Args:
            req_type: 'extra_time' (xin thêm giờ) hoặc 'false_positive'
                      (báo chặn nhầm).
            reason: Lý do nhập từ trẻ em (không được để trống).
            domain_or_app: Tên ứng dụng hoặc miền bị chặn (nếu có).

        Returns:
            Dict phản hồi từ Agent, ví dụ {"status": "sent", "request_id": ...}
        """
        if req_type not in ("extra_time", "false_positive"):
            raise ValueError("req_type phải là 'extra_time' hoặc 'false_positive'")

        if not reason or not reason.strip():
            raise ValueError("Lý do không được để trống")

        payload = {
            "type": req_type,
            "reason": reason.strip(),
            "domain_or_app": domain_or_app.strip(),
        }

        if self.use_mock:
            # Giả lập gửi thành công.
            return {
                "status": "sent",
                "request_id": "mock-req-001",
                "message": "Đã gửi yêu cầu đến phụ huynh.",
            }

        try:
            resp = self._session.post(
                f"{self.base_url}/requests",
                json=payload,
                timeout=5,
            )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:  # pragma: no cover - real path
            raise LocalIPCError(
                f"Không gửi được yêu cầu đến Agent: {exc}"
            ) from exc
