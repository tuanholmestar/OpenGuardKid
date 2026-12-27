"""Tests for TV1 Backend event/command/access-request sync, Windows Service runner, and Tray UI."""

import asyncio
import threading
import time
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from agent.config import AgentConfig
from agent.core.activity import ActivitySample
from agent.core.dns_proxy import DNSPolicyFilter
from agent.core.http_client import HTTPClient
from agent.core.process_controller import ProcessController, ProcessInfo
from agent.service.agent_service import AgentService
from agent.service.backend_sync import (
    CommandState,
    acknowledge_command,
    map_event_to_backend_payload,
    submit_access_request,
    upload_pending_events,
)
from agent.service.windows_service import (
    AgentServiceRunner,
    install_background_service,
    uninstall_background_service,
)
from agent.storage.event_store import EventStore
from agent.tray.tray_app import (
    AgentTrayApp,
    NotificationDispatcher,
    REQUEST_DIALOG_CONFIG,
    TrayStatusSnapshot,
    WarningTracker,
    prompt_request_reason,
    validate_request_reason,
)


class _FakeHTTPClient(HTTPClient):
    def __init__(self, *, post_mock=None, get_mock=None):
        super().__init__(base_url="http://localhost:8000", timeout=5.0, agent_version="0.1.0")
        self._post_mock = post_mock or AsyncMock(return_value={})
        self._get_mock = get_mock or AsyncMock(return_value={})

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return None

    async def post(self, endpoint, json_data, device_token=None, extra_headers=None):
        return await self._post_mock(
            endpoint,
            json_data=json_data,
            device_token=device_token,
            extra_headers=extra_headers,
        )

    async def get(self, endpoint, device_token=None, extra_headers=None):
        return await self._get_mock(
            endpoint,
            device_token=device_token,
            extra_headers=extra_headers,
        )


def test_map_event_to_backend_payload_matches_7_field_schema():
    event = {
        "event_id": 42,
        "ts": "2026-12-21T02:00:00+00:00",
        "device_id": "dev_1",
        "child_id": "child_1",
        "type": "blocked_domain",
        "subject": "roblox.com",
        "duration_sec": 0,
    }
    payload = map_event_to_backend_payload(event, default_policy_id="pol_1")
    assert set(payload.keys()) == {
        "ts",
        "device_id",
        "child_id",
        "type",
        "subject",
        "duration_sec",
        "policy_id",
    }
    assert payload["type"] == "blocked_domain"
    assert payload["policy_id"] == "pol_1"

    # Diagnostic-only event is not uploaded
    diag = {
        "event_id": 43,
        "ts": "2026-12-21T02:00:00+00:00",
        "device_id": "dev_1",
        "child_id": "child_1",
        "type": "heartbeat_failed",
        "subject": None,
        "duration_sec": 0,
    }
    assert map_event_to_backend_payload(diag, default_policy_id="pol_1") is None


def test_command_state_applies_lock_unlock_bonus_and_pause():
    now = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
    state = CommandState()

    assert state.apply_command({"command_type": "lock", "parameters": {"message": "Ngủ thôi"}}, now) == "lock"
    assert state.is_locked is True
    assert state.lock_message == "Ngủ thôi"

    assert state.apply_command({"command_type": "unlock"}, now) == "unlock"
    assert state.is_locked is False

    assert state.apply_command({"command_type": "bonus_15m"}, now) == "bonus_15m"
    assert state.effective_bonus_minutes(now.date()) == 15

    assert state.apply_command({"command_type": "pause_2h"}, now) == "pause_2h"
    assert state.is_paused(now) is True


@pytest.mark.asyncio
async def test_upload_events_ack_command_and_submit_access_request():
    post_mock = AsyncMock(return_value={"id": "ok", "status": "acknowledged"})
    client = _FakeHTTPClient(post_mock=post_mock)

    events = [
        {
            "event_id": 10,
            "ts": "2026-12-21T02:00:00+00:00",
            "device_id": "dev_1",
            "child_id": "child_1",
            "type": "blocked_app",
            "subject": "RobloxPlayerBeta.exe",
            "duration_sec": 0,
            "policy_id": "pol_1",
        },
        {
            "event_id": 11,
            "ts": "2026-12-21T02:00:00+00:00",
            "device_id": "dev_1",
            "child_id": "child_1",
            "type": "heartbeat_failed",
            "subject": None,
            "duration_sec": 0,
        },
    ]
    upload_res = await upload_pending_events(client, "tok", events, default_policy_id="pol_1")
    assert upload_res.synced_ids == [10]
    assert upload_res.skipped_local_ids == [11]

    acked = await acknowledge_command(client, "tok", "cmd_123")
    assert acked is True

    ok, data, err = await submit_access_request(
        client,
        "tok",
        child_id="child_1",
        device_id="dev_1",
        request_type="extra_time",
        requested_value="15m",
        reason="Làm bài tập",
    )
    assert ok is True
    assert err is None
    assert data is not None


@pytest.mark.asyncio
async def test_agent_service_end_to_end_command_lock_enforces_and_acks(tmp_path):
    called_endpoints = []

    async def _post_side_effect(endpoint, json_data=None, device_token=None, extra_headers=None):
        called_endpoints.append(endpoint)
        if endpoint == "/heartbeat":
            return {
                "policy_version": 1,
                "policy_updated": False,
                "commands": [
                    {
                        "id": "cmd_lock_1",
                        "command_type": "lock",
                        "parameters": {"message": "Đến giờ nghỉ"},
                    }
                ],
                "server_time": "2026-12-21T09:00:00Z",
            }
        return {"id": "ok", "status": "acknowledged"}

    client = _FakeHTTPClient(post_mock=AsyncMock(side_effect=_post_side_effect))
    config = AgentConfig(
        backend_base_url="http://localhost:8000",
        agent_version="0.1.0",
        http_timeout_seconds=5.0,
        pairing_code=None,
        child_id="child_1",
        device_name="PC",
        log_level="INFO",
        ed25519_public_key_pem=None,
        ed25519_key_id=None,
    )
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev_1", child_id="child_1")
    store.save_policy(
        {
            "policy_id": "pol_1",
            "version": 1,
            "timezone": "Asia/Ho_Chi_Minh",
            "weekday_quota_minutes": 120,
            "weekend_quota_minutes": 180,
            "weekly_schedule": [[True] * 48 for _ in range(7)],
        }
    )

    terminated = []
    controller = ProcessController(
        protected_pids={1},
        process_enumerator=lambda: [ProcessInfo(pid=777, name="game.exe")],
        terminator=lambda pid: (terminated.append(pid) or True, None),
    )
    notifier = NotificationDispatcher()
    dns_filter = DNSPolicyFilter()

    class _ActiveSource:
        def sample(self):
            return ActivitySample("active", "game.exe", 0)

    service = AgentService(
        store=store,
        activity_source=_ActiveSource(),
        config=config,
        http_client=client,
        device_token_provider=lambda: "device-token-xyz",
        process_controller=controller,
        dns_filter=dns_filter,
        notifier=notifier,
    )

    try:
        now = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
        await service.run_cycle(now=now, force_sync=True)

        assert service.command_state.is_locked is True
        assert "/commands/cmd_lock_1/ack" in called_endpoints
        assert terminated == [777]
        assert any("khóa" in title.lower() or "chặn" in title.lower() for title, _ in notifier.history)

        snapshot = service.get_status_snapshot(now)
        assert snapshot.is_locked is True
        assert "Đang khóa" in snapshot.format_tooltip()
    finally:
        store.close()


def test_windows_service_runner_and_dry_run_install():
    started = threading.Event()

    async def _dummy_loop(stop_event: asyncio.Event):
        started.set()
        await stop_event.wait()

    runner = AgentServiceRunner(_dummy_loop)
    thread = threading.Thread(target=runner.run_blocking)
    thread.start()
    assert started.wait(timeout=2.0)
    runner.request_stop()
    thread.join(timeout=2.0)
    assert not thread.is_alive()

    ok_in, msg_in = install_background_service(dry_run=True)
    ok_un, msg_un = uninstall_background_service(dry_run=True)
    assert ok_in and "OpenGuardKidsAgent" in msg_in
    assert ok_un and "OpenGuardKidsAgent" in msg_un


def test_harden_acl_powershell_script_ast_and_dry_run(tmp_path):
    import os
    import shutil
    import subprocess
    from pathlib import Path

    script_path = Path(__file__).resolve().parents[1] / "scripts" / "harden-acl.ps1"
    assert script_path.exists()

    if os.name != "nt" or shutil.which("powershell.exe") is None:
        pytest.skip("Windows PowerShell required to validate harden-acl.ps1 AST and DryRun")

    # 1. Verify zero PowerShell AST parse errors
    ast_cmd = (
        "$t=$null; $e=$null; "
        f"[System.Management.Automation.Language.Parser]::ParseFile('{script_path}', [ref]$t, [ref]$e) | Out-Null; "
        "if ($e.Count -gt 0) { $e | ForEach-Object { Write-Error $_ }; exit 1 }"
    )
    ast_res = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ast_cmd],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ast_res.returncode == 0, ast_res.stderr

    # 2. Verify -DryRun restricts write to SYSTEM (*S-1-5-18) & Administrators (*S-1-5-32-544)
    #    and Read-only RX to Users (*S-1-5-32-545)
    custom_data_dir = str(tmp_path / "agent_data")
    dry_res = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-DryRun",
            "-DataDir",
            custom_data_dir,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert dry_res.returncode == 0, dry_res.stderr
    assert "/inheritance:r" in dry_res.stdout
    assert "*S-1-5-18:(OI)(CI)F" in dry_res.stdout
    assert "*S-1-5-32-544:(OI)(CI)F" in dry_res.stdout
    assert "*S-1-5-32-545:(OI)(CI)RX" in dry_res.stdout

    # 3. Verify -Revert -DryRun restores inheritance and resets child ACLs
    rev_res = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-Revert",
            "-DryRun",
            "-DataDir",
            custom_data_dir,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert rev_res.returncode == 0, rev_res.stderr
    assert "/inheritance:e" in rev_res.stdout
    assert "/reset" in rev_res.stdout


def test_tray_app_snapshot_and_callbacks():
    requested = []
    dispatcher = NotificationDispatcher()
    snapshot = TrayStatusSnapshot(
        paired=True,
        online=True,
        state="active",
        used_minutes=30,
        quota_minutes=90,
        remaining_minutes=60,
        policy_name="Weekday Policy",
        dns_proxy_active=True,
    )
    tray = AgentTrayApp(
        status_provider=lambda: snapshot,
        on_request_extra_time=lambda val, rsn: requested.append(("extra", val, rsn)),
        on_report_false_positive=lambda val, rsn: requested.append(("fp", val, rsn)),
        dispatcher=dispatcher,
    )

    assert "Còn 60/90 phút" in snapshot.format_tooltip()
    assert "DNS Proxy: Đang bật" in snapshot.format_summary()

    tray._handle_extra_time()
    tray._handle_false_positive()
    assert len(requested) == 2
    assert len(dispatcher.history) == 2


def test_tray_missing_icon_stops_agent_and_never_exposes_hide_menu(monkeypatch):
    import agent.tray.tray_app as tray_module

    stopped = []
    dispatcher = NotificationDispatcher()
    tray = AgentTrayApp(
        status_provider=lambda: TrayStatusSnapshot(paired=True, online=True),
        dispatcher=dispatcher,
        on_quit=lambda: stopped.append(True),
    )

    monkeypatch.setattr(tray_module, "HAS_PYSTRAY", False)
    assert tray.start() is False
    assert stopped == [True]
    assert tray._icon is None


def test_tray_start_dispatches_startup_notification(monkeypatch):
    import agent.tray.tray_app as tray_module

    class _MenuItem:
        def __init__(self, *args, **kwargs):
            self.args = args

    class _Menu:
        def __init__(self, *items):
            self.items = items

    class _FakeIcon:
        def __init__(self, *args, **kwargs):
            self.args = args

        def run(self):
            return None

        def stop(self):
            return None

    monkeypatch.setattr(tray_module, "HAS_PYSTRAY", True)
    monkeypatch.setattr(tray_module, "_create_shield_icon_image", lambda: object())
    monkeypatch.setattr(tray_module, "pystray", type(
        "FakePystray",
        (),
        {"Menu": _Menu, "MenuItem": _MenuItem, "Icon": _FakeIcon, "Menu.SEPARATOR": object()},
    ), raising=False)

    dispatcher = NotificationDispatcher()
    tray = AgentTrayApp(
        status_provider=lambda: TrayStatusSnapshot(paired=True, online=True),
        dispatcher=dispatcher,
    )

    assert tray.start() is True
    assert any(title == "OpenGuard Kids — Agent đã khởi động" for title, _ in dispatcher.history)
    tray.stop()


def test_warning_tracker_thresholds_and_reset_on_bonus_time():
    tracker = WarningTracker()

    assert tracker.check(15) == []
    assert tracker.check(10) == [10]
    assert tracker.check(9) == []
    assert tracker.check(5) == [5]
    assert tracker.check(4) == []
    assert tracker.check(1) == [1]
    assert tracker.check(0) == []
    assert tracker.warned_thresholds == frozenset({10, 5, 1})

    # Parent grants +15m bonus -> remaining jumps to 15 -> thresholds reset
    assert tracker.check(15) == []
    assert tracker.warned_thresholds == frozenset()
    assert tracker.check(10) == [10]
    assert tracker.check(5) == [5]

    tracker.reset()
    assert tracker.warned_thresholds == frozenset()
    assert tracker.last_remaining is None
    assert tracker.check(1) == [10, 5, 1]


def test_validate_request_reason_and_headless_prompt():
    placeholder = REQUEST_DIALOG_CONFIG["extra_time"]["placeholder"]

    ok_empty, _, err_empty = validate_request_reason("   ", placeholder=placeholder)
    assert ok_empty is False
    assert err_empty is not None

    ok_ph, _, _ = validate_request_reason(placeholder, placeholder=placeholder)
    assert ok_ph is False

    ok_long, _, _ = validate_request_reason("x" * 501, placeholder=placeholder)
    assert ok_long is False

    ok_valid, cleaned, err_valid = validate_request_reason(
        "  Em cần thêm 15 phút làm bài tập Toán  ",
        placeholder=placeholder,
    )
    assert ok_valid is True
    assert cleaned == "Em cần thêm 15 phút làm bài tập Toán"
    assert err_valid is None

    val, reason = prompt_request_reason("extra_time", headless=True)
    assert val == "15m"
    assert reason


def test_tray_app_custom_reason_dialog_cancel_and_warnings():
    requested = []
    dispatcher = NotificationDispatcher()
    snapshot = TrayStatusSnapshot(paired=True, online=True, quota_minutes=60, remaining_minutes=10)

    # 1. Valid user reason submitted via dialog prompt
    tray = AgentTrayApp(
        status_provider=lambda: snapshot,
        on_request_extra_time=lambda val, rsn: requested.append(("extra", val, rsn)),
        on_report_false_positive=lambda val, rsn: requested.append(("fp", val, rsn)),
        dispatcher=dispatcher,
        reason_prompt=lambda req_type: (
            ("15m", "Em đang làm bài tập tiếng Anh")
            if req_type == "extra_time"
            else ("olm.vn", "Trang học tập bị chặn nhầm")
        ),
    )

    tray._handle_extra_time()
    tray._handle_false_positive()
    assert requested == [
        ("extra", "15m", "Em đang làm bài tập tiếng Anh"),
        ("fp", "olm.vn", "Trang học tập bị chặn nhầm"),
    ]
    assert len(dispatcher.history) == 2

    # 2. Cancelled dialog or blank reason must NOT submit or notify
    cancelled_tray = AgentTrayApp(
        status_provider=lambda: snapshot,
        on_request_extra_time=lambda val, rsn: requested.append(("extra", val, rsn)),
        on_report_false_positive=lambda val, rsn: requested.append(("fp", val, rsn)),
        dispatcher=dispatcher,
        reason_prompt=lambda req_type: None if req_type == "extra_time" else ("site.com", "   "),
    )
    cancelled_tray._handle_extra_time()
    cancelled_tray._handle_false_positive()
    assert len(requested) == 2
    assert len(dispatcher.history) == 2

    # 3. Warning tracker integration dispatches notifications once per threshold
    assert tray.check_and_notify_warnings(10) == [10]
    assert tray.check_and_notify_warnings(9) == []
    assert tray.check_and_notify_warnings(5) == [5]
    assert len(dispatcher.history) == 4


@pytest.mark.asyncio
async def test_agent_service_ws_url_and_ensure_ws_client_config_forwarding(tmp_path):
    """AgentService.ws_url resolves config.backend_base_url and _ensure_ws_client forwards TLS pins, env, and token_provider."""
    from unittest.mock import patch

    config = AgentConfig(
        backend_base_url="http://192.168.189.1:8000",
        agent_version="0.1.0",
        http_timeout_seconds=5.0,
        pairing_code=None,
        child_id="child_1",
        device_name="PC",
        log_level="INFO",
        ed25519_public_key_pem=None,
        ed25519_key_id=None,
        tls_pins_sha256="PIN_ABC",
        env="development",
    )
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev_1", child_id="child_1")
    token_provider = lambda: "live-token"

    class _ActiveSource:
        def sample(self):
            return ActivitySample("active", "app.exe", 0)

    service = AgentService(
        store=store,
        activity_source=_ActiveSource(),
        config=config,
        device_token_provider=token_provider,
    )
    try:
        assert service.ws_url == "ws://192.168.189.1:8000"
        with patch("agent.service.ws_agent_client.WebSocketAgentClient.connect", new_callable=AsyncMock) as mock_ws_connect:
            await service._ensure_ws_client("initial-token")
            mock_ws_connect.assert_awaited_once()

        assert service.ws_client is not None
        assert service.ws_client._url() == "ws://192.168.189.1:8000/ws/agent"
        assert service.ws_client.tls_pins_sha256 == "PIN_ABC"
        assert service.ws_client.env == "development"
        assert service.ws_client.token_provider is token_provider
    finally:
        store.close()


@pytest.mark.asyncio
async def test_sync_with_backend_rereads_fresh_token_after_rotation(tmp_path):
    """sync_with_backend re-reads device_token_provider() before each call instead of reusing a stale token."""
    current_token = {"value": "tok-old"}
    observed_tokens = []

    async def _post_side_effect(endpoint, json_data=None, device_token=None, extra_headers=None):
        observed_tokens.append((endpoint, device_token))
        if endpoint == "/heartbeat":
            # Simulate transparent 401 refresh rotating the stored token during heartbeat
            current_token["value"] = "tok-new"
            return {
                "policy_version": 1,
                "policy_updated": False,
                "commands": [
                    {
                        "id": "cmd_unlock_1",
                        "command_type": "unlock",
                        "parameters": {},
                    }
                ],
                "server_time": "2026-12-21T09:00:00Z",
            }
        return {"id": "ok", "status": "acknowledged"}

    async def _get_side_effect(endpoint, device_token=None, extra_headers=None):
        observed_tokens.append((endpoint, device_token))
        if endpoint == "/access-requests/device/status":
            return {"requests": []}
        return {}

    client = _FakeHTTPClient(
        post_mock=AsyncMock(side_effect=_post_side_effect),
        get_mock=AsyncMock(side_effect=_get_side_effect),
    )
    config = AgentConfig(
        backend_base_url="http://localhost:8000",
        agent_version="0.1.0",
        http_timeout_seconds=5.0,
        pairing_code=None,
        child_id="child_1",
        device_name="PC",
        log_level="INFO",
        ed25519_public_key_pem=None,
        ed25519_key_id=None,
    )
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev_1", child_id="child_1")
    store.save_policy(
        {
            "policy_id": "pol_1",
            "version": 1,
            "timezone": "Asia/Ho_Chi_Minh",
            "weekday_quota_minutes": 120,
            "weekend_quota_minutes": 180,
            "weekly_schedule": [[True] * 48 for _ in range(7)],
        }
    )
    store.log_event("blocked_app", datetime(2026, 12, 21, 8, 55, tzinfo=timezone.utc), subject="game.exe")

    class _ActiveSource:
        def sample(self):
            return ActivitySample("active", "app.exe", 0)

    service = AgentService(
        store=store,
        activity_source=_ActiveSource(),
        config=config,
        http_client=client,
        device_token_provider=lambda: current_token["value"],
    )
    try:
        now = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
        await service.sync_with_backend(now, force=True)

        assert observed_tokens[0] == ("/heartbeat", "tok-old")
        # All subsequent calls in the same cycle must see the rotated token
        subsequent = dict(observed_tokens[1:])
        assert subsequent["/access-requests/device/status"] == "tok-new"
        assert subsequent["/commands/cmd_unlock_1/ack"] == "tok-new"
        assert any(ep.startswith("/events") and tok == "tok-new" for ep, tok in observed_tokens[1:])
    finally:
        store.close()
