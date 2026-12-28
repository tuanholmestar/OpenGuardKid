"""Unit tests for Wave 1 Agent features:
- F3: wipe_cache command execution & idempotency + SQLite agent_state
- F4: persistent paused_until across restarts & offline auto-expiry
- F2: manual DNS change detection & Browser DoH policy status inspection
- F3: configurable 20-20-20 eye-break reminder + KidCompanionUI toast routing
"""

from datetime import datetime, timedelta, timezone
import logging
from subprocess import CompletedProcess
from unittest.mock import AsyncMock

import pytest

from agent.config import AgentConfig
from agent.core.activity import ActivitySample
from agent.core.dns_proxy import (
    BROWSER_DOH_HARDENING_SCRIPT,
    check_adapter_dns_status,
    inspect_browser_doh_policies,
    is_process_elevated,
)
from agent.core.eye_break import EyeBreakReminder
from agent.core.policy import parse_policy
from agent.service.agent_service import AgentService
from agent.service.backend_sync import map_event_to_backend_payload
from agent.service.ws_agent_client import UrgentCommand
from agent.storage.event_store import EventStore
from agent.tray.kid_companion import KidCompanionUI
from agent.tray.tray_app import NotificationDispatcher, TrayStatusSnapshot


class _StaticActivitySource:
    def __init__(self, sample: ActivitySample):
        self.current = sample

    def sample(self) -> ActivitySample:
        return self.current


class _FakeHTTPClient:
    def __init__(self, *, post_handler=None, get_handler=None):
        self._post_handler = post_handler or AsyncMock(return_value={})
        self._get_handler = get_handler or AsyncMock(return_value={})
        self.agent_version = "0.1.0"
        self.post_calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return None

    async def post(self, path, json_data=None, device_token=None, extra_headers=None):
        self.post_calls.append((path, json_data))
        return await self._post_handler(path, json_data=json_data, device_token=device_token)

    async def get(self, path, device_token=None, extra_headers=None):
        return await self._get_handler(path, device_token=device_token)


def _sample_policy_dict() -> dict:
    return {
        "policy_id": "pol_wave1",
        "version": 1,
        "name": "Wave1 Policy",
        "timezone": "Asia/Ho_Chi_Minh",
        "weekday_quota_minutes": 120,
        "weekend_quota_minutes": 180,
        "weekly_schedule": [[True] * 48 for _ in range(7)],
        "blocked_web_categories": [],
        "safe_search_enabled": True,
    }


def _dev_config() -> AgentConfig:
    return AgentConfig(
        backend_base_url="http://localhost:8000",
        agent_version="0.1.0",
        http_timeout_seconds=5.0,
        pairing_code=None,
        child_id="child_001",
        device_name="TEST-PC",
        log_level="INFO",
        ed25519_public_key_pem=None,
        ed25519_key_id=None,
        env="development",
        allow_checksum_only_dev=True,
    )


# ---------------------------------------------------------------------------
# 1. F3 — wipe_cache Command Execution & Idempotency
# ---------------------------------------------------------------------------


def test_event_store_agent_state_and_wipe_cached_events_scope(tmp_path):
    db_file = tmp_path / "agent.sqlite3"
    cred_file = tmp_path / "device_token.dpapi"
    cred_file.write_text("protected-dpapi-blob", encoding="utf-8")

    now = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    store = EventStore(filename=str(db_file), device_id="dev_1", child_id="child_1")
    store.save_policy(_sample_policy_dict(), now, policy_version=1)
    store.record_usage(now.date(), "chrome.exe", 180, now)
    store.log_event("domain_query", now, subject="example.org")
    store.set_state("paused_until", (now + timedelta(hours=1)).isoformat(), now)

    assert len(store.pending_events()) == 2
    assert store.get_state("paused_until") is not None

    deleted = store.wipe_cached_events()
    assert deleted == 2
    assert store.pending_events() == []
    # Never touches policy, daily quota usage, agent_state, or external credential files!
    assert store.load_policy() is not None
    assert store.daily_usage_seconds(now.date()) == 180
    assert store.get_state("paused_until") is not None
    assert cred_file.exists() and cred_file.read_text(encoding="utf-8") == "protected-dpapi-blob"

    assert store.delete_state("paused_until") is True
    assert store.get_state("paused_until") is None
    assert store.delete_state("paused_until") is False
    store.close()


@pytest.mark.asyncio
async def test_wipe_cache_via_heartbeat_is_idempotent_and_does_not_resync_or_leak_subjects(
    tmp_path,
    caplog,
):
    db_file = tmp_path / "agent.sqlite3"
    cred_file = tmp_path / "credentials.bin"
    cred_file.write_text("dpapi-secret", encoding="utf-8")

    now = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    store = EventStore(filename=str(db_file), device_id="dev_1", child_id="child_1")
    store.save_policy(_sample_policy_dict(), now, policy_version=1)
    store.log_event("domain_query", now, subject="secret-homework-site.example")
    store.log_event("blocked_app", now, subject="SuperSecretGame.exe")

    commands_to_send = [{"id": "cmd_wipe_001", "command_type": "wipe_cache", "parameters": {}}]

    async def _post_handler(path, json_data=None, device_token=None):
        if path == "/heartbeat":
            return {
                "policy_version": 1,
                "policy_updated": False,
                "commands": list(commands_to_send),
                "server_time": now.isoformat(),
            }
        if path.endswith("/ack"):
            return {"status": "acknowledged"}
        return {"id": 1}

    http_client = _FakeHTTPClient(
        post_handler=_post_handler,
        get_handler=AsyncMock(return_value={"requests": []}),
    )
    service = AgentService(
        store=store,
        activity_source=_StaticActivitySource(ActivitySample("active", "notepad.exe", 0)),
        config=_dev_config(),
        http_client=http_client,
        device_token_provider=lambda: "tok_device_123",
    )
    service._dns_notify_dedup["secret-homework-site.example"] = 123.0

    with caplog.at_level(logging.INFO, logger="openguard.agent_service"):
        hb = await service.sync_with_backend(now, force=True)

    assert hb is not None and hb.success is True
    # Events wiped locally and NOT uploaded to /events!
    assert store.pending_events() == []
    assert store.get_state("last_wipe_command_id") == "cmd_wipe_001"
    assert service._dns_notify_dedup == {}
    assert cred_file.exists()

    event_posts = [call for call in http_client.post_calls if call[0] == "/events"]
    ack_posts = [call for call in http_client.post_calls if call[0] == "/commands/cmd_wipe_001/ack"]
    assert event_posts == []
    assert len(ack_posts) == 1

    # Logs must report count only and NEVER plaintext sensitive subjects!
    combined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "cleared 2 cached events" in combined_logs
    assert "secret-homework-site.example" not in combined_logs
    assert "SuperSecretGame.exe" not in combined_logs

    # Now log a brand-new event and replay the SAME wipe_cache command_id -> idempotent!
    later = now + timedelta(minutes=2)
    store.log_event("domain_query", later, subject="new-after-wipe.edu.vn")
    hb2 = await service.sync_with_backend(later, force=True)
    assert hb2 is not None and hb2.success is True

    # ACK sent again cleanly, and the newly logged event was NOT wiped by the duplicate command
    ack_posts_after = [call for call in http_client.post_calls if call[0] == "/commands/cmd_wipe_001/ack"]
    assert len(ack_posts_after) == 2
    event_posts_after = [call for call in http_client.post_calls if call[0] == "/events"]
    assert len(event_posts_after) == 1
    assert event_posts_after[0][1]["subject"] == "new-after-wipe.edu.vn"
    store.close()


@pytest.mark.asyncio
async def test_wipe_cache_via_websocket_urgent_command_and_idempotency(tmp_path):
    db_file = tmp_path / "agent_ws.sqlite3"
    now = datetime(2026, 12, 27, 11, 0, tzinfo=timezone.utc)
    store = EventStore(filename=str(db_file), device_id="dev_1", child_id="child_1")
    store.log_event("domain_query", now, subject="private-domain.test")

    service = AgentService(
        store=store,
        activity_source=_StaticActivitySource(ActivitySample("active", "code.exe", 0)),
        config=_dev_config(),
        http_client=_FakeHTTPClient(),
        device_token_provider=lambda: "tok_ws_1",
    )

    ws_acks = []

    class _FakeWS:
        async def send_ack(self, command_id: str) -> bool:
            ws_acks.append(command_id)
            return True

    service.ws_client = _FakeWS()  # type: ignore[assignment]

    cmd = UrgentCommand(command_id="ws_wipe_42", command_type="wipe_cache", parameters={})
    await service._handle_urgent_command(cmd)
    assert store.pending_events() == []
    assert store.get_state("last_wipe_command_id") == "ws_wipe_42"
    assert ws_acks == ["ws_wipe_42"]

    # Replay duplicate WS wipe_cache -> idempotent, still ACKs cleanly without wiping new data
    store.log_event("domain_query", now + timedelta(seconds=30), subject="kept.edu.vn")
    await service._handle_urgent_command(cmd)
    assert len(store.pending_events()) == 1
    assert ws_acks == ["ws_wipe_42", "ws_wipe_42"]
    store.close()


# ---------------------------------------------------------------------------
# 2. F4 — Persistent paused_until Across Restarts & Offline Auto-Expiry
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_paused_until_persists_across_restart_and_auto_expires_offline(tmp_path):
    db_file = tmp_path / "pause.sqlite3"
    base_now = datetime.now(timezone.utc)
    store1 = EventStore(filename=str(db_file), device_id="dev_1", child_id="child_1")
    store1.save_policy(_sample_policy_dict(), base_now, policy_version=1)

    async def _post_handler(path, json_data=None, device_token=None):
        if path == "/heartbeat":
            return {
                "policy_version": 1,
                "policy_updated": False,
                "commands": [{"id": "cmd_pause_1", "command_type": "pause_2h", "parameters": {}}],
                "server_time": base_now.isoformat(),
            }
        return {"status": "acknowledged"}

    service1 = AgentService(
        store=store1,
        activity_source=_StaticActivitySource(ActivitySample("active", "notepad.exe", 0)),
        config=_dev_config(),
        http_client=_FakeHTTPClient(
            post_handler=_post_handler,
            get_handler=AsyncMock(return_value={"requests": []}),
        ),
        device_token_provider=lambda: "tok_1",
    )

    await service1.sync_with_backend(base_now, force=True)
    persisted_iso = store1.get_state("paused_until")
    assert persisted_iso is not None
    expected_until = service1.command_state.paused_until
    assert expected_until is not None
    assert service1.command_state.is_paused(base_now) is True
    store1.close()

    # Simulate Agent process restart against the same SQLite DB
    store2 = EventStore(filename=str(db_file), device_id="dev_1", child_id="child_1")
    service2 = AgentService(
        store=store2,
        activity_source=_StaticActivitySource(ActivitySample("active", "notepad.exe", 0)),
    )
    assert service2.command_state.paused_until == expected_until
    assert service2.command_state.is_paused(base_now + timedelta(minutes=30)) is True
    assert service2.policy is not None and service2.policy.policy_id == "pol_wave1"

    # Simulate offline auto-expiry when wall clock passes paused_until (no backend/http_client!)
    after_expiry = expected_until + timedelta(seconds=5)
    service2.poll_once(after_expiry)
    assert service2.command_state.paused_until is None
    assert service2.command_state.is_paused(after_expiry) is False
    assert store2.get_state("paused_until") is None
    store2.close()


@pytest.mark.asyncio
async def test_paused_until_from_heartbeat_and_cleared_on_unlock_or_lock(tmp_path):
    db_file = tmp_path / "pause_hb.sqlite3"
    now = datetime.now(timezone.utc)
    future_until = now + timedelta(hours=1, minutes=30)
    store = EventStore(filename=str(db_file), device_id="dev_1", child_id="child_1")
    store.save_policy(_sample_policy_dict(), now, policy_version=1)

    phase = {"step": 1}

    async def _post_handler(path, json_data=None, device_token=None):
        if path == "/heartbeat":
            if phase["step"] == 1:
                return {
                    "policy_version": 1,
                    "policy_updated": False,
                    "commands": [],
                    "server_time": now.isoformat(),
                    "paused_until": future_until.isoformat(),
                }
            return {
                "policy_version": 1,
                "policy_updated": False,
                "commands": [{"id": "cmd_unlock_1", "command_type": "unlock", "parameters": {}}],
                "server_time": (now + timedelta(minutes=5)).isoformat(),
            }
        return {"status": "acknowledged"}

    service = AgentService(
        store=store,
        activity_source=_StaticActivitySource(ActivitySample("active", "notepad.exe", 0)),
        config=_dev_config(),
        http_client=_FakeHTTPClient(
            post_handler=_post_handler,
            get_handler=AsyncMock(return_value={"requests": []}),
        ),
        device_token_provider=lambda: "tok_1",
    )

    await service.sync_with_backend(now, force=True)
    assert service.command_state.is_paused(now) is True
    assert store.get_state("paused_until") == future_until.isoformat()

    # Unlock command clears persisted paused_until immediately
    phase["step"] = 2
    await service.sync_with_backend(now + timedelta(minutes=5), force=True)
    assert service.command_state.paused_until is None
    assert store.get_state("paused_until") is None

    # Expired persisted timestamp in DB is cleaned up on fresh AgentService startup
    expired_iso = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    store.set_state("paused_until", expired_iso)
    restarted = AgentService(
        store=store,
        activity_source=_StaticActivitySource(ActivitySample("active", "notepad.exe", 0)),
    )
    assert restarted.command_state.paused_until is None
    assert store.get_state("paused_until") is None
    store.close()


# ---------------------------------------------------------------------------
# 3. F2 — Manual DNS Change Detection
# ---------------------------------------------------------------------------


def test_is_process_elevated_and_check_adapter_dns_status_cases():
    assert isinstance(is_process_elevated(), bool)

    ok_stdout = (
        'Configuration for interface "Wi-Fi"\n'
        "    Statically Configured DNS Servers:    127.0.0.1\n"
        "    Register with which suffix:           Primary only\n"
    )
    status_ok = check_adapter_dns_status(
        "Wi-Fi",
        "127.0.0.1",
        runner=lambda cmd: CompletedProcess(cmd, 0, stdout=ok_stdout, stderr=""),
    )
    assert status_ok["check_ok"] is True
    assert status_ok["matches_expected"] is True
    assert status_ok["tampered"] is False
    assert status_ok["configured_dns"] == ["127.0.0.1"]

    tampered_stdout = (
        'Configuration for interface "Wi-Fi"\n'
        "    Statically Configured DNS Servers:    8.8.8.8\n"
        "                                          8.8.4.4\n"
    )
    status_tampered = check_adapter_dns_status(
        "Wi-Fi",
        "127.0.0.1",
        runner=lambda cmd: CompletedProcess(cmd, 0, stdout=tampered_stdout, stderr=""),
    )
    assert status_tampered["check_ok"] is True
    assert status_tampered["matches_expected"] is False
    assert status_tampered["tampered"] is True
    assert status_tampered["configured_dns"] == ["8.8.8.8", "8.8.4.4"]

    dhcp_stdout = (
        'Configuration for interface "Wi-Fi"\n'
        "    DNS servers configured through DHCP:  192.168.1.1\n"
    )
    status_dhcp = check_adapter_dns_status(
        "Wi-Fi",
        "127.0.0.1",
        runner=lambda cmd: CompletedProcess(cmd, 0, stdout=dhcp_stdout, stderr=""),
    )
    assert status_dhcp["check_ok"] is True
    assert status_dhcp["is_dhcp"] is True
    assert status_dhcp["tampered"] is True

    # Failed netsh call fails safely (no false tamper alert)
    status_err = check_adapter_dns_status(
        "MissingAdapter",
        "127.0.0.1",
        runner=lambda cmd: CompletedProcess(cmd, 1, stdout="", stderr="not found"),
    )
    assert status_err["check_ok"] is False
    assert status_err["tampered"] is False


def test_agent_service_dns_tamper_detection_dedup_and_reset(tmp_path):
    db_file = tmp_path / "dns_tamper.sqlite3"
    store = EventStore(filename=str(db_file), device_id="dev_1", child_id="child_1")
    notifier = NotificationDispatcher()

    current_dns = {"servers": ["127.0.0.1"], "tampered": False}

    def _fake_checker(iface: str, expected: str):
        return {
            "interface_name": iface,
            "expected_dns": expected,
            "configured_dns": list(current_dns["servers"]),
            "is_dhcp": False,
            "matches_expected": not current_dns["tampered"],
            "tampered": current_dns["tampered"],
            "check_ok": True,
            "is_elevated": False,
            "error": None,
        }

    service = AgentService(
        store=store,
        activity_source=_StaticActivitySource(ActivitySample("active", "chrome.exe", 0)),
        notifier=notifier,
        expected_system_dns="127.0.0.1",
        dns_interface_name="Wi-Fi",
        dns_tamper_check_seconds=60,
        dns_status_checker=_fake_checker,
    )
    service.policy = parse_policy(_sample_policy_dict())
    service.dns_proxy_active = True

    t0 = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    # 1. Clean state -> no tamper event
    service.poll_once(t0)
    assert [e for e in store.pending_events() if e["type"] == "dns_tamper"] == []

    # 2. Switch DNS manually to 8.8.8.8 -> logs ONCE + transparent notification ONCE
    current_dns["servers"] = ["8.8.8.8"]
    current_dns["tampered"] = True
    service.poll_once(t0 + timedelta(seconds=65))

    tamper_events = [e for e in store.pending_events() if e["type"] == "dns_tamper"]
    assert len(tamper_events) == 1
    assert tamper_events[0]["subject"] == "dns_manual_change"
    assert tamper_events[0]["configured_dns"] == ["8.8.8.8"]
    assert store.get_state("dns_tamper_state") == "tampered"
    assert len(notifier.history) == 1
    assert "DNS" in notifier.history[0][0]

    # Verify backend payload mapping accepts dns_tamper for parent visibility
    mapped = map_event_to_backend_payload(tamper_events[0], default_policy_id="pol_wave1")
    assert mapped is not None
    assert mapped["subject"] == "dns_manual_change"
    assert mapped["type"] == "blocked_domain"

    # 3. Subsequent poll while still on 8.8.8.8 -> NO duplicate spam!
    service.poll_once(t0 + timedelta(seconds=130))
    tamper_events = [e for e in store.pending_events() if e["type"] == "dns_tamper"]
    assert len(tamper_events) == 1
    assert len(notifier.history) == 1

    # 4. Restored to 127.0.0.1 -> resets tamper state
    current_dns["servers"] = ["127.0.0.1"]
    current_dns["tampered"] = False
    service.poll_once(t0 + timedelta(seconds=195))
    assert store.get_state("dns_tamper_state") == "ok"

    # 5. Tampered again later -> emits fresh event
    current_dns["servers"] = ["1.1.1.1"]
    current_dns["tampered"] = True
    service.poll_once(t0 + timedelta(seconds=260))
    tamper_events = [e for e in store.pending_events() if e["type"] == "dns_tamper"]
    assert len(tamper_events) == 2
    assert len(notifier.history) == 2
    store.close()


# ---------------------------------------------------------------------------
# 4. F2 — Browser DoH Policy Status Detection
# ---------------------------------------------------------------------------


def test_inspect_browser_doh_policies_configured_misconfigured_and_missing():
    # All configured
    configured_map = {
        (r"SOFTWARE\Policies\Google\Chrome", "DnsOverHttpsMode"): "off",
        (r"SOFTWARE\Policies\Microsoft\Edge", "DnsOverHttpsMode"): "OFF",
        (r"SOFTWARE\Policies\Mozilla\Firefox\DNSOverHTTPS", "Enabled"): 0,
    }
    res_ok = inspect_browser_doh_policies(
        reg_reader=lambda subkey, name: configured_map[(subkey, name)]
    )
    assert set(res_ok.keys()) == {"chrome", "edge", "firefox"}
    for browser in ("chrome", "edge", "firefox"):
        assert res_ok[browser]["configured"] is True
        assert res_ok[browser]["recommended_script"] == BROWSER_DOH_HARDENING_SCRIPT
        assert res_ok[browser]["requires_admin_to_configure"] is True

    # Misconfigured
    misconfigured_map = {
        (r"SOFTWARE\Policies\Google\Chrome", "DnsOverHttpsMode"): "automatic",
        (r"SOFTWARE\Policies\Microsoft\Edge", "DnsOverHttpsMode"): "secure",
        (r"SOFTWARE\Policies\Mozilla\Firefox\DNSOverHTTPS", "Enabled"): 1,
    }
    res_bad = inspect_browser_doh_policies(
        reg_reader=lambda subkey, name: misconfigured_map[(subkey, name)]
    )
    assert res_bad["chrome"]["configured"] is False
    assert res_bad["chrome"]["raw_value"] == "automatic"
    assert res_bad["edge"]["configured"] is False
    assert res_bad["edge"]["raw_value"] == "secure"
    assert res_bad["firefox"]["configured"] is False
    assert res_bad["firefox"]["raw_value"] == 1

    # Missing keys / FileNotFoundError
    def _missing_reader(_subkey, _name):
        raise FileNotFoundError("registry key not present")

    res_missing = inspect_browser_doh_policies(reg_reader=_missing_reader)
    for browser in ("chrome", "edge", "firefox"):
        assert res_missing[browser]["configured"] is False
        assert res_missing[browser]["raw_value"] is None


# ---------------------------------------------------------------------------
# 5. F3 — Configurable 20-20-20 Eye-Break Reminder
# ---------------------------------------------------------------------------


def test_eye_break_reminder_active_accumulation_idle_reset_snooze_and_no_spam():
    with pytest.raises(ValueError):
        EyeBreakReminder(interval_minutes=4)
    with pytest.raises(ValueError):
        EyeBreakReminder(interval_minutes=121)

    reminder = EyeBreakReminder(
        interval_minutes=5,
        break_seconds=20,
        snooze_minutes=5,
        max_snoozes=2,
        enabled=True,
    )

    # Accumulates active seconds cleanly
    assert reminder.record_activity("active", 120.0) is None
    assert reminder.active_seconds == 120.0

    # Idle resets cleanly
    assert reminder.record_activity("idle", 10.0, idle_seconds=310) is None
    assert reminder.active_seconds == 0.0

    # Locked also pauses/resets cleanly
    assert reminder.record_activity("active", 200.0) is None
    assert reminder.record_activity("locked", 10.0) is None
    assert reminder.active_seconds == 0.0

    # Reach 5-minute (300s) threshold -> emits once, does NOT spam
    assert reminder.record_activity("active", 290.0) is None
    event1 = reminder.record_activity("active", 15.0)
    assert event1 is not None
    assert "20-20-20" in event1.title
    assert reminder.is_reminder_due is True
    assert reminder.record_activity("active", 30.0) is None  # no spam!

    # Snooze #1 -> fires again after 5 more minutes (300s) of active time
    assert reminder.snooze() is True
    assert reminder.snooze_count == 1
    assert reminder.snoozes_remaining == 1
    assert reminder.record_activity("active", 299.0) is None
    event2 = reminder.record_activity("active", 2.0)
    assert event2 is not None

    # Snooze #2 -> reaches max_snoozes=2; 3rd snooze rejected
    assert reminder.snooze() is True
    assert reminder.snooze_count == 2
    assert reminder.can_snooze is False
    assert reminder.snooze() is False

    # Acknowledge break -> resets active seconds & snooze count
    reminder.acknowledge_break()
    assert reminder.active_seconds == 0.0
    assert reminder.snooze_count == 0
    assert reminder.can_snooze is True
    assert reminder.is_reminder_due is False

    # Disabled mode emits nothing
    reminder.configure(enabled=False)
    assert reminder.record_activity("active", 1000.0) is None


def test_agent_service_wires_eye_break_notification_to_kid_companion_toast(tmp_path):
    db_file = tmp_path / "eye_break.sqlite3"
    store = EventStore(filename=str(db_file), device_id="dev_1", child_id="child_1")

    companion = KidCompanionUI(
        status_provider=lambda: TrayStatusSnapshot(paired=True, online=True),
        headless=True,
    )
    companion.start()

    notifier = NotificationDispatcher(sink=companion.handle_notification)
    reminder = EyeBreakReminder(interval_minutes=5, break_seconds=20)
    service = AgentService(
        store=store,
        activity_source=_StaticActivitySource(ActivitySample("active", "word.exe", 0)),
        poll_seconds=300,
        notifier=notifier,
        eye_break_reminder=reminder,
    )

    t0 = datetime(2026, 12, 27, 13, 0, tzinfo=timezone.utc)
    service.poll_once(t0)
    assert notifier.history == []

    # 300s active -> triggers 20-20-20 reminder once
    service.poll_once(t0 + timedelta(seconds=300))
    assert len(notifier.history) == 1
    title, msg = notifier.history[0]
    assert title == "OpenGuard Kids — Nghỉ mắt 20-20-20"
    assert "20 giây" in msg

    # KidCompanionUI received it as a gentle cheerful toast (mood="happy")
    assert len(companion.popup_events) == 1
    popup = companion.popup_events[0]
    assert popup.category == "notice"
    assert popup.mood == "happy"
    assert "20-20-20" in popup.title

    # Next active poll does NOT spam!
    service.poll_once(t0 + timedelta(seconds=360))
    assert len(notifier.history) == 1
    companion.stop()
    store.close()
