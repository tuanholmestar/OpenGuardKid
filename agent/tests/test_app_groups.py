"""Unit and integration tests for Wave 2A F1: Per-App-Group Budget Tracking & Enforcement."""

import asyncio
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from agent.config import AgentConfig
from agent.core.activity import ActivitySample
from agent.core.app_groups import (
    AppGroupBudgetTracker,
    AppGroupRule,
    parse_app_groups,
)
from agent.core.http_client import (
    AgentAPIError,
    AgentConnectionError,
    AgentTimeoutError,
    HTTPClient,
)
from agent.core.process_controller import ProcessController, ProcessInfo
from agent.service.agent_service import AgentService
from agent.service.backend_sync import fetch_app_groups
from agent.storage.event_store import EventStore
from agent.tray.tray_app import NotificationDispatcher


class _SequenceActivitySource:
    def __init__(self, samples):
        self._samples = list(samples)
        self._idx = 0

    def sample(self) -> ActivitySample:
        item = self._samples[min(self._idx, len(self._samples) - 1)]
        self._idx += 1
        return item


class _FakeHTTPClient(HTTPClient):
    def __init__(self, *, post_mock=None, get_mock=None):
        super().__init__(base_url="http://localhost:8000", timeout=5.0, agent_version="0.1.0")
        self._post_mock = post_mock or AsyncMock(return_value={})
        self._get_mock = get_mock or AsyncMock(return_value={})

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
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


def _make_config() -> AgentConfig:
    return AgentConfig(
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


def test_parse_app_groups_and_name_sha256_matching():
    sha_game = "a" * 64
    payload = {
        "child_id": "child_1",
        "groups": [
            {
                "id": "grp_games",
                "name": "Trò chơi",
                "daily_limit_min": 30,
                "items": [
                    {"app_identifier": "Steam.exe", "display_name": "Steam"},
                    {"app_identifier": sha_game.upper(), "display_name": "Custom Game"},
                ],
            },
            {
                "id": "grp_study",
                "name": "Học tập",
                "daily_limit_min": None,
                "items": [
                    {"app_identifier": "Code.exe", "display_name": "VS Code"},
                ],
            },
        ],
    }
    rules = parse_app_groups(payload)
    assert len(rules) == 2
    assert rules[0].daily_limit_min == 30
    assert rules[1].daily_limit_min is None

    tracker = AppGroupBudgetTracker(rules, today=date(2026, 12, 28))
    # Process name matching is case-insensitive and strips directory paths
    assert tracker.resolve_group("STEAM.EXE").id == "grp_games"
    assert tracker.resolve_group(r"C:\Program Files\Steam\steam.exe").id == "grp_games"
    # SHA-256 matching resolves regardless of process name
    assert tracker.resolve_group("renamed_launcher.exe", executable_sha256=sha_game).id == "grp_games"
    assert tracker.resolve_group("code.exe").id == "grp_study"
    assert tracker.resolve_group("notepad.exe") is None


def test_single_group_ownership_prevents_double_counting():
    sha_shared = "b" * 64
    rules = [
        AppGroupRule(
            id="grp_first",
            name="Nhóm 1",
            daily_limit_min=10,
            app_identifiers=("roblox.exe", sha_shared),
        ),
        AppGroupRule(
            id="grp_second",
            name="Nhóm 2",
            daily_limit_min=5,
            app_identifiers=("roblox.exe", sha_shared, "discord.exe"),
        ),
    ]
    tracker = AppGroupBudgetTracker(rules, today=date(2026, 12, 28))

    # Duplicate identifier in second group is stripped at rule registration
    assert "roblox.exe" in tracker.rules[0].app_identifiers
    assert "roblox.exe" not in tracker.rules[1].app_identifiers
    assert tracker.rules[1].app_identifiers == ("discord.exe",)

    status = tracker.record_active_seconds("roblox.exe", 60, executable_sha256=sha_shared)
    assert status is not None
    assert status.group_id == "grp_first"
    assert tracker.get_usage_seconds("grp_first") == 60
    assert tracker.get_usage_seconds("grp_second") == 0


def test_independent_multi_group_tracking_and_daily_rollover(tmp_path):
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev_1", child_id="child_1")
    try:
        tracker = AppGroupBudgetTracker(
            [
                AppGroupRule(id="g1", name="Giải trí", daily_limit_min=10, app_identifiers=("vlc.exe",)),
                AppGroupRule(id="g2", name="Trò chơi", daily_limit_min=5, app_identifiers=("steam.exe",)),
            ],
            store=store,
            today=date(2026, 12, 28),
        )
        day1 = date(2026, 12, 28)
        day2 = date(2026, 12, 29)

        tracker.record_active_seconds("vlc.exe", 120, today=day1)
        tracker.record_active_seconds("steam.exe", 300, today=day1)

        assert tracker.get_usage_seconds("g1", today=day1) == 120
        assert tracker.get_usage_seconds("g2", today=day1) == 300
        assert tracker.is_app_group_exceeded("vlc.exe", today=day1) is None
        assert tracker.is_app_group_exceeded("steam.exe", today=day1).id == "g2"

        # Rollover to next local date resets usage and clears exceeded state
        assert tracker.get_usage_seconds("g1", today=day2) == 0
        assert tracker.get_usage_seconds("g2", today=day2) == 0
        assert tracker.is_app_group_exceeded("steam.exe", today=day2) is None

        # Day 1 totals remain intact in SQLite
        assert tracker.get_usage_seconds("g2", today=day1) == 300
    finally:
        store.close()


def test_unlimited_group_never_blocked(tmp_path):
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev_1", child_id="child_1")
    terminated_pids = []
    notifier = NotificationDispatcher()
    pc = ProcessController(
        process_enumerator=lambda: [ProcessInfo(pid=2222, name="anki.exe", exe=r"C:\Anki\anki.exe")],
        terminator=lambda pid: (terminated_pids.append(pid) or True, None),
    )
    source = _SequenceActivitySource([ActivitySample("active", "anki.exe", 0)] * 5)
    service = AgentService(
        store=store,
        activity_source=source,
        poll_seconds=60,
        process_controller=pc,
        notifier=notifier,
    )
    service.set_app_groups(
        [
            {
                "id": "grp_study",
                "name": "Học tập",
                "daily_limit_min": None,
                "items": [{"app_identifier": "anki.exe"}],
            }
        ]
    )

    try:
        t0 = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)
        for idx in range(5):
            service.poll_once(t0 + timedelta(seconds=60 * idx))

        status = service.app_group_tracker.get_group_status("grp_study")
        assert status is not None
        assert status.used_seconds == 240
        assert status.limit_seconds is None
        assert status.exceeded is False
        assert terminated_pids == []
        assert notifier.history == []
        blocked_rows = store.connection.execute(
            "SELECT * FROM events WHERE event_type = 'blocked_app'"
        ).fetchall()
        assert len(blocked_rows) == 0
    finally:
        store.close()


def test_limited_group_exceeded_notifies_logs_and_enforces_with_sha256_and_protections(tmp_path):
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev_1", child_id="child_1")
    sha_game = "c" * 64
    terminated_pids = []
    notifier = NotificationDispatcher()

    running = [
        ProcessInfo(pid=3333, name="custom_launcher.exe", exe=r"C:\Games\custom_launcher.exe"),
        ProcessInfo(pid=4444, name="explorer.exe", exe=r"C:\Windows\explorer.exe"),
    ]
    pc = ProcessController(
        process_enumerator=lambda: running,
        terminator=lambda pid: (terminated_pids.append(pid) or True, None),
        hash_provider=lambda exe: sha_game if "custom_launcher.exe" in exe else "d" * 64,
    )
    source = _SequenceActivitySource(
        [
            ActivitySample("active", "custom_launcher.exe", 0),
            ActivitySample("active", "custom_launcher.exe", 0),
            ActivitySample("active", "custom_launcher.exe", 0),
            ActivitySample("active", "explorer.exe", 0),
        ]
    )
    service = AgentService(
        store=store,
        activity_source=source,
        poll_seconds=60,
        process_controller=pc,
        notifier=notifier,
    )
    service.set_app_groups(
        [
            {
                "id": "grp_games",
                "name": "Trò chơi",
                "daily_limit_min": 1,
                "items": [
                    {"app_identifier": sha_game},
                    # Even if explorer.exe is mistakenly listed, PROTECTED_PROCESSES blocks termination.
                    {"app_identifier": "explorer.exe"},
                ],
            }
        ]
    )

    try:
        t0 = datetime(2026, 12, 28, 14, 0, tzinfo=timezone.utc)
        service.poll_once(t0)
        assert terminated_pids == []
        assert notifier.history == []

        # +30s -> 30s used (< 60s limit), still allowed
        service.poll_once(t0 + timedelta(seconds=30))
        assert service.app_group_tracker.get_usage_seconds("grp_games") == 30
        assert terminated_pids == []

        # +30s -> 60s used (>= 60s limit), exceeded -> notify + blocked_app + terminate 3333
        service.poll_once(t0 + timedelta(seconds=60))
        assert service.app_group_tracker.get_usage_seconds("grp_games") == 60
        assert terminated_pids == [3333]
        assert len(notifier.history) == 1
        title, message = notifier.history[0]
        assert "custom_launcher.exe" in message
        assert "Hết ngân sách nhóm Trò chơi" in message

        blocked_rows = store.connection.execute(
            "SELECT subject, details_json FROM events WHERE event_type = 'blocked_app'"
        ).fetchall()
        assert len(blocked_rows) == 1
        assert blocked_rows[0]["subject"] == "custom_launcher.exe"

        # Protected process explorer.exe must NEVER be terminated or notified as blocked
        service.poll_once(t0 + timedelta(seconds=90))
        assert 4444 not in terminated_pids
        assert len(notifier.history) == 1
    finally:
        store.close()


def test_limited_group_respects_dry_run_and_skips_idle_locked_paused(tmp_path):
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev_1", child_id="child_1")
    terminated_pids = []
    notifier = NotificationDispatcher()
    pc = ProcessController(
        process_enumerator=lambda: [ProcessInfo(pid=5555, name="roblox.exe", exe=r"C:\Roblox\roblox.exe")],
        terminator=lambda pid: (terminated_pids.append(pid) or True, None),
        dry_run=True,
    )
    source = _SequenceActivitySource(
        [
            ActivitySample("idle", None, 400),
            ActivitySample("locked", None, 0),
            ActivitySample("active", "roblox.exe", 0),
            ActivitySample("active", "roblox.exe", 0),
        ]
    )
    service = AgentService(
        store=store,
        activity_source=source,
        poll_seconds=60,
        process_controller=pc,
        notifier=notifier,
    )
    service.set_app_groups(
        [
            {
                "id": "grp_games",
                "name": "Games",
                "daily_limit_min": 1,
                "items": [{"app_identifier": "roblox.exe"}],
            }
        ]
    )

    try:
        t0 = datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc)
        # Idle and locked polls accrue 0 usage
        service.poll_once(t0)
        service.poll_once(t0 + timedelta(seconds=60))
        assert service.app_group_tracker.get_usage_seconds("grp_games") == 0

        # Pause suppresses accrual & enforcement
        service.command_state.paused_until = t0 + timedelta(hours=1)
        service.poll_once(t0 + timedelta(seconds=120))
        service.poll_once(t0 + timedelta(seconds=180))
        assert service.app_group_tracker.get_usage_seconds("grp_games") == 0
        assert notifier.history == []

        # Clear pause -> simulate 60s active usage to exceed limit under dry_run=True
        service.command_state.paused_until = None
        service.app_group_tracker.record_active_seconds(
            "roblox.exe",
            60,
            today=service._local_date(t0 + timedelta(seconds=240)),
        )
        service.poll_once(t0 + timedelta(seconds=240))
        assert terminated_pids == []
        assert len(service.last_enforcement_actions) == 1
        assert service.last_enforcement_actions[0].terminated is False
        assert len(notifier.history) == 1
    finally:
        store.close()


def test_app_group_usage_persists_across_agent_service_restart(tmp_path):
    db_path = str(tmp_path / "agent.sqlite3")
    t0 = datetime(2026, 12, 28, 11, 0, tzinfo=timezone.utc)

    store1 = EventStore(db_path, device_id="dev_1", child_id="child_1")
    service1 = AgentService(
        store=store1,
        activity_source=_SequenceActivitySource([ActivitySample("active", "steam.exe", 0)] * 3),
        poll_seconds=60,
    )
    service1.set_app_groups(
        [
            {
                "id": "grp_games",
                "name": "Trò chơi",
                "daily_limit_min": 2,
                "items": [{"app_identifier": "steam.exe"}],
            }
        ]
    )
    service1.poll_once(t0)
    service1.poll_once(t0 + timedelta(seconds=60))
    assert service1.app_group_tracker.get_usage_seconds("grp_games") == 60
    store1.close()

    # Restart with a brand-new EventStore + AgentService pointing at the same SQLite DB
    store2 = EventStore(db_path, device_id="dev_1", child_id="child_1")
    notifier2 = NotificationDispatcher()
    terminated_pids = []
    pc2 = ProcessController(
        process_enumerator=lambda: [ProcessInfo(pid=7777, name="steam.exe", exe=r"C:\Steam\steam.exe")],
        terminator=lambda pid: (terminated_pids.append(pid) or True, None),
    )
    service2 = AgentService(
        store=store2,
        activity_source=_SequenceActivitySource([ActivitySample("active", "steam.exe", 0)] * 2),
        poll_seconds=60,
        process_controller=pc2,
        notifier=notifier2,
    )
    try:
        # Persisted rules and prior 60s usage are restored automatically from agent_state
        assert len(service2.app_group_tracker.rules) == 1
        assert service2.app_group_tracker.get_usage_seconds("grp_games", today=service2._local_date(t0)) == 60

        # Advancing another 60s crosses the 2-minute (120s) budget and triggers enforcement
        service2.poll_once(t0 + timedelta(seconds=120))
        service2.poll_once(t0 + timedelta(seconds=180))
        assert service2.app_group_tracker.get_usage_seconds("grp_games") == 120
        assert terminated_pids == [7777]
        assert len(notifier2.history) == 1
        assert "Hết ngân sách nhóm Trò chơi" in notifier2.history[0][1]
    finally:
        store2.close()


@pytest.mark.asyncio
async def test_fetch_app_groups_handles_200_404_and_connection_errors():
    ok_client = _FakeHTTPClient(
        get_mock=AsyncMock(
            return_value={
                "child_id": "child_1",
                "groups": [
                    {
                        "id": "grp_1",
                        "name": "Games",
                        "daily_limit_min": 45,
                        "items": [{"app_identifier": "steam.exe"}],
                    }
                ],
            }
        )
    )
    groups = await fetch_app_groups(ok_client, "dev-tok")
    assert groups is not None
    assert len(groups) == 1
    assert groups[0]["id"] == "grp_1"
    ok_client._get_mock.assert_awaited_once_with(
        "/api/agent/app-groups",
        device_token="dev-tok",
        extra_headers=None,
    )

    not_found_client = _FakeHTTPClient(
        get_mock=AsyncMock(side_effect=AgentAPIError("Not Found", status_code=404))
    )
    assert await fetch_app_groups(not_found_client, "dev-tok") is None

    conn_err_client = _FakeHTTPClient(
        get_mock=AsyncMock(side_effect=AgentConnectionError("Connection refused"))
    )
    assert await fetch_app_groups(conn_err_client, "dev-tok") is None

    timeout_client = _FakeHTTPClient(
        get_mock=AsyncMock(side_effect=AgentTimeoutError("Timed out"))
    )
    assert await fetch_app_groups(timeout_client, "dev-tok") is None


@pytest.mark.asyncio
async def test_sync_with_backend_fetches_app_groups_best_effort(tmp_path):
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev_1", child_id="child_1")
    post_mock = AsyncMock(
        return_value={
            "policy_version": 0,
            "policy_updated": False,
            "commands": [],
            "server_time": "2026-12-28T09:00:00Z",
        }
    )

    async def _get_side_effect(endpoint, device_token=None, extra_headers=None):
        if endpoint == "/access-requests/device/status":
            return {"requests": []}
        if endpoint == "/api/agent/app-groups":
            return {
                "child_id": "child_1",
                "groups": [
                    {
                        "id": "grp_remote",
                        "name": "Giải trí",
                        "daily_limit_min": 20,
                        "items": [{"app_identifier": "spotify.exe"}],
                    }
                ],
            }
        raise AgentAPIError("Not Found", status_code=404)

    client = _FakeHTTPClient(post_mock=post_mock, get_mock=AsyncMock(side_effect=_get_side_effect))
    service = AgentService(
        store=store,
        activity_source=_SequenceActivitySource([ActivitySample("active", "spotify.exe", 0)]),
        config=_make_config(),
        http_client=client,
        device_token_provider=lambda: "tok-123",
    )
    try:
        t0 = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)
        hb = await service.sync_with_backend(t0, force=True)
        assert hb is not None and hb.success is True
        assert [r.id for r in service.app_group_tracker.rules] == ["grp_remote"]
        assert service.app_group_tracker.resolve_group("spotify.exe").id == "grp_remote"

        # If /api/agent/app-groups returns 404 later, sync_with_backend still succeeds and keeps cached rules
        async def _get_404(endpoint, device_token=None, extra_headers=None):
            if endpoint == "/access-requests/device/status":
                return {"requests": []}
            raise AgentAPIError("Not Found", status_code=404)

        client._get_mock = AsyncMock(side_effect=_get_404)
        hb2 = await service.sync_with_backend(t0 + timedelta(minutes=2), force=True)
        assert hb2 is not None and hb2.success is True
        assert [r.id for r in service.app_group_tracker.rules] == ["grp_remote"]
    finally:
        store.close()
