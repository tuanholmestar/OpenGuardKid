"""Unit tests for the ChildView-styled OpenGuard Kids Agent desktop app."""

import json
import sys
from pathlib import Path

from agent.config import ENV_DEVELOPMENT, ENV_PRODUCTION
from agent.tray.gui_app import (
    DOMAIN_CHIPS,
    EXTRA_TIME_CHIPS,
    REASON_CHIPS,
    GuiSettings,
    compute_progress_pct,
    format_request_status_label,
    format_status_badge,
    load_gui_settings,
    pick_mascot_mood,
    save_gui_settings,
    validate_pair_inputs,
)
from agent.tray.tray_app import TrayStatusSnapshot


def test_gui_settings_roundtrip_and_clamping(tmp_path: Path):
    settings = GuiSettings(
        backend_url="http://192.168.1.10:8000/",
        env="development",
        allow_checksum_only_dev=True,
        dns_interface="Ethernet 2",
        dns_port=99999,
        poll_seconds=0,
        enforce=True,
        enable_dns_proxy=True,
        configure_system_dns=True,
        device_name="VM-Win10",
        child_display_name="Bo",
    )
    assert settings.backend_url == "http://192.168.1.10:8000"
    assert settings.dns_port == 65535
    assert settings.poll_seconds == 1

    target = tmp_path / "gui_settings.json"
    save_gui_settings(settings, path=target)
    loaded = load_gui_settings(path=target)

    assert loaded.backend_url == "http://192.168.1.10:8000"
    assert loaded.env == ENV_DEVELOPMENT
    assert loaded.allow_checksum_only_dev is True
    assert loaded.dns_interface == "Ethernet 2"
    assert loaded.enforce is True
    assert loaded.device_name == "VM-Win10"
    assert loaded.child_display_name == "Bo"

    raw = json.loads(target.read_text(encoding="utf-8"))
    for forbidden in ("device_token", "pairing_code", "password", "private_key"):
        assert forbidden not in raw


def test_production_never_enables_checksum_only_fallback():
    settings = GuiSettings(
        backend_url="https://api.example.com",
        env=ENV_PRODUCTION,
        allow_checksum_only_dev=True,
    )
    cfg = settings.to_agent_config()
    assert cfg.env == ENV_PRODUCTION
    assert cfg.allow_checksum_only_dev is False
    try:
        cfg.validate_for_operation()
        raise AssertionError("Expected ValueError in production without Ed25519 key")
    except ValueError as exc:
        assert "OGK_ED25519_PUBLIC_KEY_PEM" in str(exc)


def test_validate_pair_inputs_normalizes_and_rejects_invalid():
    ok, err, cid, code, name = validate_pair_inputs(" child123 ", "ab12-cd34", " VM-Kid ")
    assert ok is True and err == ""
    assert (cid, code, name) == ("child123", "AB12CD34", "VM-Kid")

    assert validate_pair_inputs("", "AB12CD34", "VM-Kid")[0] is False
    assert validate_pair_inputs("child123", "short", "VM-Kid")[0] is False
    assert validate_pair_inputs("child123", "AB12CD3!", "VM-Kid")[0] is False
    assert validate_pair_inputs("child123", "AB12CD34", "A")[0] is False


def test_compute_progress_pct_and_status_badges():
    assert compute_progress_pct(30, 60) == 50
    assert compute_progress_pct(90, 60) == 100
    assert compute_progress_pct(10, 0) == 0

    assert format_status_badge(None, running=False, paired=False)[0] == "Chưa ghép đôi"
    assert format_status_badge(None, running=False, paired=True)[0] == "Đang dừng"
    assert format_status_badge(TrayStatusSnapshot(paired=True, state="active"), running=True, paired=True)[0] == "Đang bảo vệ"
    assert format_status_badge(TrayStatusSnapshot(paired=True, state="paused"), running=True, paired=True)[0] == "Tạm dừng"
    assert format_status_badge(TrayStatusSnapshot(paired=True, is_locked=True), running=True, paired=True)[0] == "Đang khóa"


def test_child_view_mascot_mood_and_chips():
    assert "+15 phút" in EXTRA_TIME_CHIPS
    assert "olm.vn" in DOMAIN_CHIPS
    assert len(REASON_CHIPS) == 3

    assert pick_mascot_mood(None) == "celebrate"
    assert pick_mascot_mood(TrayStatusSnapshot(is_locked=True)) == "locked"
    assert pick_mascot_mood(TrayStatusSnapshot(state="paused")) == "sleepy"
    assert pick_mascot_mood(TrayStatusSnapshot(quota_minutes=60, remaining_minutes=8)) == "wave"
    assert pick_mascot_mood(TrayStatusSnapshot(quota_minutes=60, remaining_minutes=30)) == "celebrate"

    assert format_request_status_label("approved") == "Được đồng ý"
    assert format_request_status_label("rejected") == "Hẹn lần sau"
    assert format_request_status_label("pending") == "Đang chờ"


def test_main_parse_args_supports_gui_flag(monkeypatch):
    from agent import main as agent_main

    monkeypatch.setattr(sys, "argv", ["agent.main", "--gui"])
    args = agent_main.parse_args()
    assert args.gui is True

