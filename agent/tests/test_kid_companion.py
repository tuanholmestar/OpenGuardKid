"""Unit tests for Sunny Storybook KidCompanionUI, tray/CLI wiring, DNS popup trigger, and pythonw safety."""

import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone

import pytest

from agent.config import AgentConfig
from agent.core.activity import ActivitySample
from agent.core.logging import setup_logging
from agent.main import (
    ensure_safe_stdio,
    load_runtime_env_file,
    parse_args,
    print_banner,
    run_agent,
)
from agent.service.agent_service import AgentService
from agent.service.pairing import PairingResult
from agent.storage.event_store import EventStore
from agent.tray.kid_companion import (
    UNLOCK_CELEBRATION_MESSAGE,
    KidCompanionUI,
    detect_lock_transition,
    draw_guardy,
    format_pairing_error_message,
    format_remaining_time_heading,
    format_status_pill,
    normalize_pairing_code,
    prompt_pairing_gui,
)
from agent.tray.tray_app import (
    AgentTrayApp,
    NotificationDispatcher,
    TrayStatusSnapshot,
)


class _MockCanvas:
    """Lightweight fake Tkinter Canvas to verify `draw_guardy` across all moods headlessly."""

    def __init__(self, width: int = 88, height: int = 88) -> None:
        self._cfg = {"width": str(width), "height": str(height)}
        self.ops: list[tuple[str, tuple]] = []

    def cget(self, key: str) -> str:
        return self._cfg[key]

    def delete(self, tag: str) -> None:
        self.ops.append(("delete", (tag,)))

    def create_oval(self, *args, **kwargs) -> int:
        self.ops.append(("oval", args))
        return len(self.ops)

    def create_polygon(self, *args, **kwargs) -> int:
        self.ops.append(("polygon", args))
        return len(self.ops)

    def create_arc(self, *args, **kwargs) -> int:
        self.ops.append(("arc", args))
        return len(self.ops)

    def create_rectangle(self, *args, **kwargs) -> int:
        self.ops.append(("rect", args))
        return len(self.ops)

    def create_line(self, *args, **kwargs) -> int:
        self.ops.append(("line", args))
        return len(self.ops)

    def create_text(self, *args, **kwargs) -> int:
        self.ops.append(("text", args))
        return len(self.ops)


def test_should_show_popup_15s_dedup_and_expiry():
    ui = KidCompanionUI(
        status_provider=lambda: TrayStatusSnapshot(paired=True, online=True),
        headless=True,
        dedup_seconds=15.0,
    )

    assert ui.should_show_popup("domain_blocked:tiktok.com", now=100.0) is True
    # Duplicate within 15 seconds is suppressed (case-insensitive)
    assert ui.should_show_popup("domain_blocked:TikTok.com", now=105.0) is False
    assert ui.should_show_popup("domain_blocked:tiktok.com", now=114.99) is False
    # Distinct target is allowed immediately
    assert ui.should_show_popup("domain_blocked:roblox.com", now=105.0) is True
    # After 15 seconds, the original key expires and can show again
    assert ui.should_show_popup("domain_blocked:tiktok.com", now=115.0) is True


def test_detect_lock_transition_all_states():
    pause_dt = datetime(2026, 12, 27, 15, 30, tzinfo=timezone.utc)
    active = TrayStatusSnapshot(paired=True, online=True, is_locked=False, paused_until=None)
    locked = TrayStatusSnapshot(
        paired=True,
        online=True,
        is_locked=True,
        lock_message="Đến giờ ăn tối rồi con nhé!",
    )
    paused = TrayStatusSnapshot(
        paired=True,
        online=True,
        is_locked=False,
        paused_until=pause_dt,
    )

    # Initial startup snapshots
    assert detect_lock_transition(None, active) is None
    assert detect_lock_transition(None, locked) == "locked"
    assert detect_lock_transition(None, paused) == "paused"

    # Active -> Locked / Paused
    assert detect_lock_transition(active, locked) == "locked"
    assert detect_lock_transition(active, paused) == "paused"

    # Locked / Paused -> Unlocked
    assert detect_lock_transition(locked, active) == "unlocked"
    assert detect_lock_transition(paused, active) == "unlocked"

    # Cross transitions between Paused and Locked
    assert detect_lock_transition(paused, locked) == "locked"
    assert detect_lock_transition(locked, paused) == "paused"

    # Steady states produce no transition spam
    assert detect_lock_transition(active, active) is None
    assert detect_lock_transition(locked, locked) is None
    assert KidCompanionUI.detect_lock_transition(paused, paused) is None


def test_headless_lifecycle_notification_routing_and_overlay_transitions():
    state = {
        "snapshot": TrayStatusSnapshot(
            paired=True,
            online=True,
            used_minutes=20,
            quota_minutes=90,
            remaining_minutes=70,
        )
    }

    ui = KidCompanionUI(
        status_provider=lambda: state["snapshot"],
        headless=True,
    )
    dispatcher = NotificationDispatcher(sink=ui.handle_notification)

    assert ui.start() is True
    assert ui.is_running is True
    assert ui.is_main_window_visible is True
    assert ui.overlay_mode is None

    # Hiding via close button withdraws to tray without stopping UI
    ui.hide_main_window()
    assert ui.is_main_window_visible is False
    assert ui.is_running is True
    ui.show_main_window()
    assert ui.is_main_window_visible is True

    # 1. Domain blocked notification routes to domain_blocked card with 15s dedup
    dispatcher.notify_domain_blocked("tiktok.com")
    dispatcher.notify_domain_blocked("tiktok.com")  # duplicate suppressed
    assert len(ui.popup_events) == 1
    assert ui.popup_events[-1].category == "domain_blocked"
    assert ui.popup_events[-1].target == "tiktok.com"
    assert ui.popup_events[-1].mood == "alert"
    assert "tiktok.com" in ui.latest_notice

    # 2. App blocked notification routes to app_blocked card
    dispatcher.notify_app_blocked("RobloxPlayerBeta.exe", "blocked_app")
    assert len(ui.popup_events) == 2
    assert ui.popup_events[-1].category == "app_blocked"
    assert ui.popup_events[-1].target == "RobloxPlayerBeta.exe"
    assert ui.popup_events[-1].mood == "alert"

    # 3. Remaining time warning & quota reached
    dispatcher.notify_warning(5)
    assert ui.popup_events[-1].mood == "alert"
    assert "5 phút" in ui.popup_events[-1].message

    dispatcher.notify_quota_reached()
    assert ui.popup_events[-1].mood == "sleepy"
    assert "60 giây" in ui.popup_events[-1].message

    # 4. Parent access-request reply (approved -> celebrate, rejected -> happy)
    dispatcher.notify_access_request_resolved("thêm 15 phút", "approved", "Làm bài tốt nhé con!")
    assert ui.popup_events[-1].mood == "celebrate"
    assert "Làm bài tốt nhé con!" in ui.popup_events[-1].message

    dispatcher.notify_access_request_resolved("báo chặn nhầm", "rejected", "Trang này là game nhé")
    assert ui.popup_events[-1].mood == "happy"

    # 5. Lock -> Unlock transition triggers overlay state and celebration toast
    state["snapshot"] = TrayStatusSnapshot(
        paired=True,
        online=True,
        is_locked=True,
        lock_message="Nghỉ mắt 15 phút nha con!",
    )
    dispatcher.notify_device_locked("Nghỉ mắt 15 phút nha con!")
    assert ui.overlay_mode == "locked"
    assert "Nghỉ mắt 15 phút nha con!" in ui.latest_notice

    state["snapshot"] = TrayStatusSnapshot(
        paired=True,
        online=True,
        is_locked=False,
        paused_until=None,
    )
    assert ui.refresh_status_once() == "unlocked"
    assert ui.overlay_mode is None
    assert ui.popup_events[-1].category == "unlocked"
    assert ui.popup_events[-1].message == UNLOCK_CELEBRATION_MESSAGE
    assert ui.popup_events[-1].mood == "celebrate"

    ui.stop()
    assert ui.is_running is False
    assert ui.is_main_window_visible is False


def test_draw_guardy_and_sunny_storybook_formatters():
    for mood in ("happy", "sleepy", "locked", "alert", "celebrate"):
        canvas = _MockCanvas(96, 96)
        rendered = draw_guardy(canvas, mood)
        assert rendered == mood
        assert len(canvas.ops) >= 8

    # Fallback on unknown mood
    fallback_canvas = _MockCanvas(64, 64)
    assert draw_guardy(fallback_canvas, "unknown") == "happy"

    active_snap = TrayStatusSnapshot(
        paired=True,
        online=True,
        used_minutes=30,
        quota_minutes=90,
        remaining_minutes=60,
    )
    pill_text, _, _, _ = format_status_pill(active_snap)
    assert pill_text == "🟢 Đang hoạt động vui vẻ"
    headline, _, ratio, _ = format_remaining_time_heading(active_snap)
    assert headline == "Còn 60 / 90 phút hôm nay"
    assert abs(ratio - (60 / 90)) < 1e-6

    paused_snap = TrayStatusSnapshot(
        paired=True,
        online=True,
        paused_until=datetime(2026, 12, 27, 21, 15),
    )
    paused_pill, _, _, _ = format_status_pill(paused_snap)
    assert paused_pill == "🌙 Đang tạm nghỉ đến 21:15"

    locked_snap = TrayStatusSnapshot(paired=True, online=True, is_locked=True)
    locked_pill, _, _, _ = format_status_pill(locked_snap)
    assert locked_pill == "🔒 Máy đang tạm khóa bởi Bố/Mẹ"


def test_tray_open_guardy_menu_item_and_cli_gui_flags(monkeypatch):
    import agent.tray.tray_app as tray_module

    captured_items = []

    class _MenuItem:
        def __init__(self, text, action, default=False):
            self.text = text
            self.action = action
            self.default = default
            captured_items.append(self)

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
    monkeypatch.setattr(
        tray_module,
        "pystray",
        type("FakePystray", (), {"Menu": _Menu, "MenuItem": _MenuItem, "Icon": _FakeIcon}),
        raising=False,
    )

    opened = []
    tray = AgentTrayApp(
        status_provider=lambda: TrayStatusSnapshot(paired=True, online=True),
        on_open_window=lambda: opened.append(True),
        dispatcher=NotificationDispatcher(),
    )
    assert tray.start() is True
    assert captured_items[0].text == "Mở cửa sổ Guardy"
    assert captured_items[0].default is True
    captured_items[0].action()
    assert opened == [True]
    tray.stop()

    # CLI flags: --tray auto-enables GUI unless --no-gui is passed; --gui works standalone
    args_tray = parse_args(["--run", "--tray"])
    assert bool(args_tray.gui or (args_tray.tray and not args_tray.no_gui)) is True

    args_no_gui = parse_args(["--run", "--tray", "--no-gui"])
    assert bool(args_no_gui.gui or (args_no_gui.tray and not args_no_gui.no_gui)) is False

    args_gui_only = parse_args(["--run", "--gui"])
    assert bool(args_gui_only.gui or (args_gui_only.tray and not args_gui_only.no_gui)) is True


def test_record_dns_event_triggers_kid_companion_domain_blocked_popup(tmp_path):
    store = EventStore(str(tmp_path / "dns_events.sqlite3"), device_id="dev_1", child_id="child_1")

    class _IdleSource:
        def sample(self):
            return ActivitySample("active", "msedge.exe", 0)

    ui = KidCompanionUI(
        status_provider=lambda: TrayStatusSnapshot(paired=True, online=True),
        headless=True,
    )
    ui.start()
    notifier = NotificationDispatcher(sink=ui.handle_notification)
    service = AgentService(
        store=store,
        activity_source=_IdleSource(),
        notifier=notifier,
    )
    try:
        now = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
        # Browser fires multiple DNS queries (A, AAAA, HTTPS) for blocked domain
        service.record_dns_event("blocked_domain", "tiktok.com", {"reason": "social"}, now=now)
        service.record_dns_event("blocked_domain", "tiktok.com", {"reason": "social"}, now=now + timedelta(seconds=1))
        # Allowed DNS query must NOT trigger blocked popup
        service.record_dns_event("dns_allowed", "vietjack.com", {}, now=now)
        # Second distinct blocked domain triggers immediately
        service.record_dns_event("blocked_domain", "roblox.com", {"reason": "games"}, now=now)

        assert len(notifier.history) == 2
        assert notifier.history[0] == (
            "OpenGuard Kids — Đã chặn trang web",
            "Tên miền tiktok.com nằm trong danh sách bị chặn.",
        )
        assert len(ui.popup_events) == 2
        assert [p.target for p in ui.popup_events] == ["tiktok.com", "roblox.com"]
    finally:
        ui.stop()
        store.close()


def test_pythonw_none_stdio_safety_guard(tmp_path, monkeypatch):
    """Simulate pythonw.exe where sys.stdout and sys.stderr are None."""
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)

    # 1. setup_logging directly with None stdout/stderr must not crash
    log = setup_logging("INFO")
    log.info("Logging while stdout/stderr are None works safely")

    # 2. ensure_safe_stdio redirects None streams to log file so print() never crashes
    fallback_stream = ensure_safe_stdio(log_dir=tmp_path)
    try:
        assert fallback_stream is not None
        assert sys.stdout is fallback_stream
        assert sys.stderr is fallback_stream
        print_banner()
        log2 = setup_logging("INFO")
        log2.info("Banner and logger work after ensure_safe_stdio")
    finally:
        if fallback_stream is not None:
            fallback_stream.close()

    log_file = tmp_path / "agent_gui.log"
    assert log_file.exists()
    content = log_file.read_text(encoding="utf-8")
    assert "OpenGuard Kids Windows Agent" in content


def test_normalize_pairing_code_and_friendly_error_messages():
    # Valid 8-char alphanumeric codes (including lowercase, whitespace, dashes)
    ok, code, err = normalize_pairing_code("A1B2C3D4")
    assert (ok, code, err) == (True, "A1B2C3D4", None)

    ok2, code2, err2 = normalize_pairing_code("  a1b2 - c3d4 \n")
    assert (ok2, code2, err2) == (True, "A1B2C3D4", None)

    # Empty / whitespace-only
    ok_empty, code_empty, err_empty = normalize_pairing_code("   -  ")
    assert ok_empty is False
    assert code_empty == ""
    assert err_empty is not None

    # Too short / too long
    ok_short, code_short, err_short = normalize_pairing_code("a1b2")
    assert ok_short is False
    assert code_short == "A1B2"
    assert "8 ký tự" in (err_short or "")

    ok_long, code_long, err_long = normalize_pairing_code("A1B2C3D4E5")
    assert ok_long is False
    assert code_long == "A1B2C3D4E5"
    assert "8 ký tự" in (err_long or "")

    # Symbols and non-ASCII accents rejected
    for bad_input in ("A1B2@3D4", "A1B2_3D4", "A1B2Đ3D4", "A1B2!3D4"):
        ok_sym, _, err_sym = normalize_pairing_code(bad_input)
        assert ok_sym is False
        assert err_sym is not None

    # Friendly Vietnamese error mapper for common HTTP pairing error codes
    assert "Child ID" in format_pairing_error_message(PairingResult(False, error_code=404))
    assert "hết hạn" in format_pairing_error_message(PairingResult(False, error_code=410))
    assert "không đúng" in format_pairing_error_message(PairingResult(False, error_code=422))
    assert "máy chủ" in format_pairing_error_message(PairingResult(False, error_code=503))


def test_load_runtime_env_file_fills_unset_without_overriding_explicit_env(tmp_path):
    runtime_json = tmp_path / "runtime_env.json"
    runtime_json.write_text(
        json.dumps(
            {
                "OGK_BACKEND_URL": "http://192.168.1.50:8000",
                "OGK_ED25519_PUBLIC_KEY_PEM": "MCowBQYDK2VwAyEAtestpublickey",
                "OGK_ED25519_KEY_ID": "key-2026",
                "OGK_CHILD_ID": "child-from-json",
                "OGK_ENV": "production",
                # Disallowed / secret / security-sensitive keys must be ignored:
                "OGK_PAIRING_CODE": "SECRET88",
                "OGK_ALLOW_CHECKSUM_ONLY_DEV": "1",
                "DEVICE_TOKEN": "should-never-load",
                "PYTHONPATH": "C:\\malicious",
            }
        ),
        encoding="utf-8",
    )

    fake_env = {
        "OGK_BACKEND_URL": "http://explicit-override:9000",
        "OGK_CHILD_ID": "",  # empty string is treated as unset and filled
    }
    loaded = load_runtime_env_file(path=runtime_json, environ=fake_env)

    # Explicit non-empty env var is preserved
    assert fake_env["OGK_BACKEND_URL"] == "http://explicit-override:9000"
    assert "OGK_BACKEND_URL" not in loaded

    # Unset / blank public runtime keys are populated
    assert fake_env["OGK_ED25519_PUBLIC_KEY_PEM"] == "MCowBQYDK2VwAyEAtestpublickey"
    assert fake_env["OGK_ED25519_KEY_ID"] == "key-2026"
    assert fake_env["OGK_CHILD_ID"] == "child-from-json"
    assert fake_env["OGK_ENV"] == "production"

    # Disallowed / secret keys are strictly ignored
    assert "OGK_PAIRING_CODE" not in fake_env
    assert "OGK_ALLOW_CHECKSUM_ONLY_DEV" not in fake_env
    assert "DEVICE_TOKEN" not in fake_env
    assert "PYTHONPATH" not in fake_env

    # Missing or malformed file returns {} cleanly without raising
    assert load_runtime_env_file(path=tmp_path / "does_not_exist.json", environ={}) == {}
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not-valid-json", encoding="utf-8")
    assert load_runtime_env_file(path=bad_json, environ={}) == {}


def test_prompt_pairing_gui_headless_never_spawns_tk_window(monkeypatch):
    cfg = AgentConfig(
        backend_base_url="http://localhost:8000",
        agent_version="0.1.0",
        http_timeout_seconds=5.0,
        pairing_code=None,
        child_id="child-1",
        device_name="Kid-PC",
        log_level="INFO",
        ed25519_public_key_pem=None,
        ed25519_key_id=None,
    )

    # Even if tkinter.Tk were replaced with an assertion bomb, headless=True never touches it
    import tkinter as tk

    def _forbid_tk(*_args, **_kwargs):
        raise AssertionError("Real Tk window must NEVER open in headless mode")

    monkeypatch.setattr(tk, "Tk", _forbid_tk)

    called = []
    res = prompt_pairing_gui(
        cfg,
        on_verify=lambda *a: (called.append(a) or PairingResult(True)),
        headless=True,
    )
    assert res is None
    assert called == []

    # KidCompanionUI.prompt_pairing in headless mode also returns None safely
    ui = KidCompanionUI(
        status_provider=lambda: TrayStatusSnapshot(paired=False),
        headless=True,
    )
    ui.start()
    assert ui.prompt_pairing(cfg, on_verify=lambda *a: PairingResult(True)) is None
    ui.stop()


def test_tray_menu_includes_repair_device_when_on_repair_supplied(monkeypatch):
    import agent.tray.tray_app as tray_module

    captured_items = []

    class _MenuItem:
        def __init__(self, text, action, default=False):
            self.text = text
            self.action = action
            self.default = default
            captured_items.append(self)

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
    monkeypatch.setattr(
        tray_module,
        "pystray",
        type("FakePystray", (), {"Menu": _Menu, "MenuItem": _MenuItem, "Icon": _FakeIcon}),
        raising=False,
    )

    repaired = []
    tray = AgentTrayApp(
        status_provider=lambda: TrayStatusSnapshot(paired=True, online=True),
        on_repair=lambda: repaired.append(True),
        dispatcher=NotificationDispatcher(),
    )
    assert tray.start() is True
    repair_items = [
        item for item in captured_items if isinstance(item.text, str) and "Ghép lại thiết bị" in item.text
    ]
    assert len(repair_items) == 1
    assert repair_items[0].text == "🔄 Ghép lại thiết bị"
    repair_items[0].action()
    assert repaired == [True]
    tray.stop()


@pytest.mark.asyncio
async def test_run_agent_auto_pairs_via_gui_or_exits_cleanly_on_cancel(tmp_path, monkeypatch):
    import agent.main as main_module

    cfg = AgentConfig(
        backend_base_url="http://localhost:8000",
        agent_version="0.1.0",
        http_timeout_seconds=5.0,
        pairing_code=None,
        child_id="child-initial",
        device_name="Kid-PC",
        log_level="INFO",
        ed25519_public_key_pem=None,
        ed25519_key_id=None,
        env="development",
        allow_checksum_only_dev=True,
    )

    # 1. User cancels GUI Pairing Wizard -> exits cleanly with code 0
    monkeypatch.setattr(main_module, "_load_device_token_safe", lambda: None)
    wizard_calls = []

    def _cancel_wizard(*args, **kwargs):
        wizard_calls.append(("cancel", args, kwargs))
        return None

    monkeypatch.setattr(main_module, "prompt_pairing_gui", _cancel_wizard)
    rc_cancel = await run_agent(
        cfg,
        db_path=str(tmp_path / "cancel.sqlite3"),
        enable_gui=True,
        headless_gui=False,
    )
    assert rc_cancel == 0
    assert len(wizard_calls) == 1

    # 2. User completes GUI Pairing Wizard -> reloads token/device_id/child_id and enters live monitoring
    token_state = {"token": None, "device_id": None, "child_id": None}
    monkeypatch.setattr(main_module, "_load_device_token_safe", lambda: token_state["token"])
    monkeypatch.setattr(main_module, "load_device_id", lambda: token_state["device_id"])
    monkeypatch.setattr(main_module, "load_child_id", lambda: token_state["child_id"])

    stop_event = asyncio.Event()

    def _success_wizard(*args, **kwargs):
        token_state["token"] = "fresh-dpapi-token"
        token_state["device_id"] = "dev-paired-99"
        token_state["child_id"] = "child-paired-99"
        return PairingResult(
            success=True,
            device_id="dev-paired-99",
            device_token="fresh-dpapi-token",
            child_id="child-paired-99",
        )

    observed_store_ids = []

    async def _fake_run_cycle(self, *args, **kwargs):
        observed_store_ids.append((self.store.device_id, self.store.child_id, self._current_token()))
        stop_event.set()
        return ActivitySample("active", "explorer.exe", 0)

    async def _noop_ws(self, _tok):
        return None

    monkeypatch.setattr(main_module, "prompt_pairing_gui", _success_wizard)
    monkeypatch.setattr(AgentService, "run_cycle", _fake_run_cycle)
    monkeypatch.setattr(AgentService, "_ensure_ws_client", _noop_ws)

    rc_ok = await run_agent(
        cfg,
        db_path=str(tmp_path / "paired.sqlite3"),
        poll_seconds=1,
        enable_gui=True,
        headless_gui=False,
        stop_event=stop_event,
    )
    assert rc_ok == 0
    assert observed_store_ids == [("dev-paired-99", "child-paired-99", "fresh-dpapi-token")]


@pytest.mark.asyncio
async def test_live_tray_repair_clears_old_credentials_updates_runtime_ids_and_syncs(
    tmp_path, monkeypatch
):
    import agent.main as main_module
    import agent.tray.tray_app as tray_module

    captured_items = []

    class _MenuItem:
        def __init__(self, text, action, default=False):
            self.text = text
            self.action = action
            self.default = default
            captured_items.append(self)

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
    monkeypatch.setattr(
        tray_module,
        "pystray",
        type("FakePystray", (), {"Menu": _Menu, "MenuItem": _MenuItem, "Icon": _FakeIcon}),
        raising=False,
    )

    state = {
        "token": "old-token",
        "device_id": "dev-old",
        "child_id": "child-old",
        "cleared": 0,
    }
    monkeypatch.setattr(main_module, "_load_device_token_safe", lambda: state["token"])
    monkeypatch.setattr(main_module, "load_device_id", lambda: state["device_id"])
    monkeypatch.setattr(main_module, "load_child_id", lambda: state["child_id"])

    async def _fake_clear_pairing(_cfg):
        state["cleared"] += 1
        state["token"] = None
        state["device_id"] = None
        state["child_id"] = None
        return True

    monkeypatch.setattr(main_module, "clear_pairing", _fake_clear_pairing)

    def _fake_repair_wizard(*_args, **_kwargs):
        state["token"] = "new-token-after-repair"
        state["device_id"] = "dev-new-77"
        state["child_id"] = "child-new-77"
        return PairingResult(
            success=True,
            device_id="dev-new-77",
            device_token="new-token-after-repair",
            child_id="child-new-77",
        )

    monkeypatch.setattr(main_module, "prompt_pairing_gui", _fake_repair_wizard)

    stop_event = asyncio.Event()
    cycles = []

    async def _fake_run_cycle(self, *args, **kwargs):
        force = bool(kwargs.get("force_sync", False))
        cycles.append((self.store.device_id, self.store.child_id, force, self._current_token()))
        if len(cycles) == 1:
            # First live monitoring cycle: trigger "🔄 Ghép lại thiết bị" from Tray menu!
            repair_btn = next(
                it for it in captured_items if isinstance(it.text, str) and "Ghép lại thiết bị" in it.text
            )
            repair_btn.action()
        elif force:
            # Forced immediate sync after re-pair succeeded!
            stop_event.set()
        return ActivitySample("active", "explorer.exe", 0)

    async def _noop_ws(self, _tok):
        return None

    monkeypatch.setattr(AgentService, "run_cycle", _fake_run_cycle)
    monkeypatch.setattr(AgentService, "_ensure_ws_client", _noop_ws)

    cfg = AgentConfig(
        backend_base_url="http://localhost:8000",
        agent_version="0.1.0",
        http_timeout_seconds=5.0,
        pairing_code=None,
        child_id="child-old",
        device_name="Kid-PC",
        log_level="INFO",
        ed25519_public_key_pem=None,
        ed25519_key_id=None,
        env="development",
        allow_checksum_only_dev=True,
    )

    rc = await run_agent(
        cfg,
        db_path=str(tmp_path / "repair.sqlite3"),
        poll_seconds=2,
        enable_tray=True,
        enable_gui=True,
        stop_event=stop_event,
    )
    assert rc == 0
    assert state["cleared"] == 1
    assert cycles[0] == ("dev-old", "child-old", False, "old-token")
    assert ("dev-new-77", "child-new-77", True, "new-token-after-repair") in cycles
    assert cfg.child_id == "child-new-77"
