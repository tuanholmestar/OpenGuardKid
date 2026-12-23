"""Unit tests cho agent/tray: LocalIPCClient (mock + HTTP) và WarningLogic.

Chạy:
    pytest tests/test_tray_ipc_and_warnings.py -v
"""

from __future__ import annotations

import os
import sys
from unittest.mock import patch

import pytest

# Đảm bảo có thể import agent.tray khi chạy từ root repo.
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

os.environ.setdefault("TRAY_USE_MOCK", "true")

from agent.tray.ipc_client import LocalIPCClient, LocalIPCError  # noqa: E402
from agent.tray.warning_logic import WARNING_THRESHOLDS, WarningTracker  # noqa: E402


# --------------------------------------------------------------------------- #
# LocalIPCClient – chế độ mock
# --------------------------------------------------------------------------- #

def test_local_ipc_client_mock_get_status():
    """Mock mode trả về trạng thái giả lập, không gọi HTTP."""
    client = LocalIPCClient(use_mock=True)
    status = client.get_status()

    assert "remaining_minutes" in status
    assert "daily_limit_minutes" in status
    assert "locked" in status
    assert "lock_reason" in status
    assert "parent_message" in status
    assert isinstance(status["remaining_minutes"], int)
    assert isinstance(status["locked"], bool)


def test_local_ipc_client_mock_send_request_extra_time():
    """Mock mode gửi yêu cầu thêm giờ thành công."""
    client = LocalIPCClient(use_mock=True)
    resp = client.send_request("extra_time", "Em còn làm bài tập", "")

    assert resp["status"] == "sent"
    assert "message" in resp


def test_local_ipc_client_mock_send_request_false_positive():
    """Mock mode gửi báo chặn nhầm thành công."""
    client = LocalIPCClient(use_mock=True)
    resp = client.send_request("false_positive", "Trang giáo dục bị chặn sai", "truongthpt.edu.vn")

    assert resp["status"] == "sent"
    assert "request_id" in resp


def test_local_ipc_client_send_request_empty_reason_rejected():
    """Lý do trống bị từ chối trước khi gửi."""
    client = LocalIPCClient(use_mock=True)
    with pytest.raises(ValueError):
        client.send_request("extra_time", "   ")


def test_local_ipc_client_send_request_invalid_type_rejected():
    """req_type không hợp lệ bị từ chối."""
    client = LocalIPCClient(use_mock=True)
    with pytest.raises(ValueError):
        client.send_request("invalid_type", "lí do")


# --------------------------------------------------------------------------- #
# LocalIPCClient – mock HTTP bằng unittest.mock.patch
# --------------------------------------------------------------------------- #

def test_local_ipc_client_real_mode_sends_correct_header_and_payload():
    """Real mode: gửi đúng header X-Local-Token và payload JSON."""
    client = LocalIPCClient(use_mock=False, base_url="http://127.0.0.1:9999", local_token="test-token-123")

    fake_response = {
        "remaining_minutes": 30,
        "daily_limit_minutes": 90,
        "locked": False,
        "lock_reason": "",
        "parent_message": "",
    }

    with patch("agent.tray.ipc_client.requests.Session.get") as mock_get:
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = fake_response
        mock_get.return_value.raise_for_status.return_value = None

        status = client.get_status()

        assert status["remaining_minutes"] == 30
        assert status["locked"] is False

        # Kiểm tra header X-Local-Token được đính kèm.
        call_kwargs = mock_get.call_args.kwargs
        headers = call_kwargs.get("headers", {})
        # Session header đã được cập nhật trong __init__, không nhất thiết nằm trong kwargs của get.
        # Kiểm tra qua session headers thay vì call kwargs.
        assert client._session.headers.get("X-Local-Token") == "test-token-123"


def test_local_ipc_client_real_mode_send_request_payload():
    """Real mode send_request gửi payload đúng cấu trúc."""
    client = LocalIPCClient(use_mock=False, base_url="http://127.0.0.1:9999", local_token="tok")

    fake_response = {"status": "sent", "request_id": "req-abc"}

    with patch("agent.tray.ipc_client.requests.Session.post") as mock_post:
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = fake_response
        mock_post.return_value.raise_for_status.return_value = None

        resp = client.send_request("extra_time", "em muốn vẽ thêm", "Paint.exe")

        assert resp == fake_response
        # Kiểm tra payload được gửi đúng.
        sent_json = mock_post.call_args.kwargs["json"]
        assert sent_json["type"] == "extra_time"
        assert sent_json["reason"] == "em muốn vẽ thêm"
        assert sent_json["domain_or_app"] == "Paint.exe"


def test_local_ipc_client_real_mode_request_failure_raises():
    """Real mode: lỗi HTTP ném LocalIPCError."""
    client = LocalIPCClient(use_mock=False, base_url="http://127.0.0.1:9999", local_token="tok")

    with patch("agent.tray.ipc_client.requests.Session.get") as mock_get:
        import requests

        mock_get.side_effect = requests.ConnectionError("mất kết nối")

        with pytest.raises(LocalIPCError):
            client.get_status()


# --------------------------------------------------------------------------- #
# WarningLogic – 10/5/1 phút
# --------------------------------------------------------------------------- #

def test_warning_thresholds_default():
    """Giá trị mặc định của WARNING_THRESHOLDS là (10, 5, 1)."""
    assert WARNING_THRESHOLDS == (10, 5, 1)


def test_warning_no_alert_when_plenty_of_time():
    """Còn nhiều thời gian => không cảnh báo."""
    tracker = WarningTracker()
    assert tracker.check(60) == []
    assert tracker.check(11) == []


def test_warning_alerts_each_threshold_once():
    """Mỗi mốc chỉ cảnh báo 1 lần khi thời gian giảm dần."""
    tracker = WarningTracker()

    assert tracker.check(10) == [10]  # Bật 10 phút
    assert tracker.check(9) == []  # Chưa đến mốc mới
    assert tracker.check(5) == [5]  # Bật 5 phút
    assert tracker.check(4) == []  # Chưa đến mốc mới
    assert tracker.check(1) == [1]  # Bật 1 phút
    assert tracker.check(0) == []  # Đã hết, không có mốc mới


def test_warning_reset_when_time_increases():
    """Thời gian tăng (phụ huynh thưởng) => reset, cho phép cảnh báo lại mốc cũ."""
    tracker = WarningTracker()

    tracker.check(10)  # [10]
    tracker.check(5)  # [5]
    tracker.check(1)  # [1]

    # Thưởng thêm giờ: 1 -> 20, reset trạng thái cảnh báo
    assert tracker.check(20) == []  # Reset, không cảnh báo khi còn nhiều thời gian

    # Sau reset, giảm lại đến 10 => có thể cảnh báo lại mốc 10
    assert tracker.check(10) == [10]


def test_warning_custom_thresholds():
    """Có thể cấu hình ngưỡng tùy chỉnh."""
    tracker = WarningTracker(thresholds=(3, 1))
    assert tracker.check(3) == [3]
    assert tracker.check(2) == []
    assert tracker.check(1) == [1]
