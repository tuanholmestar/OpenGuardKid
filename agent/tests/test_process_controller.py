"""Unit tests for TV1 Process Controller."""

from agent.core.policy import AgentPolicy
from agent.core.process_controller import (
    ProcessController,
    ProcessInfo,
    normalize_group_name,
)


def _make_policy(app_rules=None, group_limits=None) -> AgentPolicy:
    return AgentPolicy.from_dict(
        {
            "id": "pol_pc_001",
            "version": 2,
            "name": "Process Test Policy",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "schedule_matrix": [[1] * 48 for _ in range(7)],
            "group_limits": group_limits
            or {
                "study_unlimited": True,
                "study_min": 120,
                "games_min": 30,
                "entertainment_min": 60,
            },
            "app_rules": app_rules
            or [
                {
                    "id": "r1",
                    "name": "Roblox",
                    "process_name": "RobloxPlayerBeta.exe",
                    "sha256": "a" * 64,
                    "group": "Trò chơi",
                    "blocked": True,
                },
                {
                    "id": "r2",
                    "name": "Minecraft",
                    "process_name": "javaw.exe",
                    "sha256": "b" * 64,
                    "group": "games",
                    "blocked": False,
                },
                {
                    "id": "r3",
                    "name": "VS Code",
                    "process_name": "Code.exe",
                    "sha256": "c" * 64,
                    "group": "Học tập",
                    "blocked": False,
                },
            ],
            "blocked_web_categories": [],
            "safe_search_enabled": True,
        }
    )


def test_normalize_group_name_vietnamese_and_english():
    assert normalize_group_name("Học tập") == "study"
    assert normalize_group_name("study") == "study"
    assert normalize_group_name("Trò chơi") == "games"
    assert normalize_group_name("Giải trí") == "entertainment"
    assert normalize_group_name("Khác") == "other"


def test_never_terminates_protected_system_processes():
    terminated_pids = []
    procs = [
        ProcessInfo(pid=4, name="System"),
        ProcessInfo(pid=500, name="explorer.exe"),
        ProcessInfo(pid=600, name="svchost.exe"),
        ProcessInfo(pid=9999, name="RobloxPlayerBeta.exe"),
    ]
    controller = ProcessController(
        protected_pids={1234},
        process_enumerator=lambda: procs,
        terminator=lambda pid: (terminated_pids.append(pid) or True, None),
    )

    actions = controller.enforce(_make_policy(), device_locked=True)

    assert terminated_pids == [9999]
    assert len(actions) == 1
    assert actions[0].process_name == "RobloxPlayerBeta.exe"
    assert actions[0].reason == "device_locked"


def test_blocks_explicit_app_rule_by_name_and_sha256_rename_bypass():
    terminated_pids = []
    procs = [
        ProcessInfo(pid=2001, name="RobloxPlayerBeta.exe", exe="C:/Games/Roblox.exe"),
        ProcessInfo(pid=2002, name="renamed_game.exe", exe="C:/Temp/renamed.exe"),
        ProcessInfo(pid=2003, name="Code.exe", exe="C:/VSCode/Code.exe"),
    ]
    hashes = {
        "C:/Temp/renamed.exe": "a" * 64,  # Same SHA-256 as blocked Roblox rule
        "C:/VSCode/Code.exe": "c" * 64,
    }
    controller = ProcessController(
        protected_pids={1},
        process_enumerator=lambda: procs,
        terminator=lambda pid: (terminated_pids.append(pid) or True, None),
        hash_provider=lambda path: hashes.get(path),
    )

    actions = controller.enforce(_make_policy())

    assert terminated_pids == [2001, 2002]
    assert all(a.reason == "app_rule_blocked" for a in actions)


def test_enforces_group_limit_for_games_but_respects_study_unlimited():
    terminated_pids = []
    procs = [
        ProcessInfo(pid=3001, name="javaw.exe"),
        ProcessInfo(pid=3002, name="Code.exe"),
    ]
    controller = ProcessController(
        protected_pids={1},
        process_enumerator=lambda: procs,
        terminator=lambda pid: (terminated_pids.append(pid) or True, None),
    )

    actions = controller.enforce(
        _make_policy(),
        usage_by_app_seconds={"javaw.exe": 31 * 60, "Code.exe": 300 * 60},
    )

    assert terminated_pids == [3001]
    assert actions[0].reason == "group_limit_exceeded:games"


def test_pause_suspends_policy_blocks_but_lock_overrides_pause():
    terminated_pids = []
    procs = [ProcessInfo(pid=4001, name="RobloxPlayerBeta.exe")]
    controller = ProcessController(
        protected_pids={1},
        process_enumerator=lambda: procs,
        terminator=lambda pid: (terminated_pids.append(pid) or True, None),
    )

    # Paused -> no termination
    assert controller.enforce(_make_policy(), paused=True, quota_exceeded=True) == []
    assert terminated_pids == []

    # Locked overrides pause -> terminated
    actions = controller.enforce(_make_policy(), paused=True, device_locked=True)
    assert len(actions) == 1
    assert terminated_pids == [4001]


def test_dry_run_logs_without_terminating():
    called = []
    procs = [ProcessInfo(pid=5001, name="RobloxPlayerBeta.exe")]
    controller = ProcessController(
        protected_pids={1},
        process_enumerator=lambda: procs,
        terminator=lambda pid: (called.append(pid) or True, None),
        dry_run=True,
    )

    actions = controller.enforce(_make_policy())

    assert len(actions) == 1
    assert actions[0].terminated is False
    assert called == []
