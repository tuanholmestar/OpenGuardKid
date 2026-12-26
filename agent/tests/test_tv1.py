"""Unit tests for TV1 Windows Agent: activity tracking, policy evaluation, SQLite store, and sync."""

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import requests

from agent.core.activity import ActivitySample, classify_device_state
from agent.core.policy import AgentPolicy
from agent.service.agent_service import AgentService, PolicySource
from agent.storage.event_store import EventStore


def make_policy(weekday_quota=120, weekend_quota=180, allowed=True):
    schedule = [[allowed] * 48 for _ in range(7)]
    return AgentPolicy.from_dict({
        "policy_id": "policy-test",
        "timezone": "Asia/Ho_Chi_Minh",
        "weekday_quota_minutes": weekday_quota,
        "weekend_quota_minutes": weekend_quota,
        "weekly_schedule": schedule,
    })


def make_backend_policy_envelope(
    weekday_limit_min=90,
    weekend_limit_min=150,
    allowed_bit=1,
    version=2,
):
    matrix = [[allowed_bit] * 48 for _ in range(7)]
    return {
        "policy": {
            "id": "pol_backend_001",
            "child_id": "child_001",
            "name": "Weekday School Policy",
            "version": version,
            "is_active": True,
            "weekday_limit_min": weekday_limit_min,
            "weekend_limit_min": weekend_limit_min,
            "group_limits": {
                "study_unlimited": True,
                "study_min": 120,
                "games_min": 30,
                "entertainment_min": 60,
            },
            "schedule_matrix": matrix,
            "app_rules": [
                {
                    "id": "rule_1",
                    "name": "Roblox",
                    "process_name": "RobloxPlayerBeta.exe",
                    "sha256": "a" * 64,
                    "group": "games",
                    "blocked": True,
                }
            ],
            "blocked_web_categories": ["adult", "gambling"],
            "safe_search_enabled": True,
            "created_by_parent_id": "parent_001",
            "created_at": "2026-12-08T10:00:00Z",
        },
        "policy_version": version,
        "checksum": "0" * 64,
        "signature": "sig",
        "signature_algorithm": "HMAC-SHA256",
        "key_id": "v1",
    }


class SequenceActivitySource:
    def __init__(self, *samples):
        self.samples = list(samples)

    def sample(self):
        return self.samples.pop(0)


class PolicyTests(unittest.TestCase):
    def test_validates_seven_by_forty_eight_schedule(self):
        policy = make_policy()

        self.assertEqual(len(policy.weekly_schedule), 7)
        self.assertTrue(all(len(day) == 48 for day in policy.weekly_schedule))

    def test_selects_weekday_and_weekend_quotas(self):
        policy = make_policy(weekday_quota=100, weekend_quota=200)

        self.assertEqual(
            policy.quota_for(datetime(2026, 12, 7)),
            100,
        )
        self.assertEqual(
            policy.quota_for(datetime(2026, 12, 12)),
            200,
        )

    def test_maps_schedule_slot_using_policy_timezone(self):
        schedule = [[False] * 48 for _ in range(7)]
        schedule[0][18] = True
        policy = AgentPolicy.from_dict({
            "policy_id": "policy-test",
            "timezone": "Asia/Ho_Chi_Minh",
            "weekday_quota_minutes": 120,
            "weekend_quota_minutes": 180,
            "weekly_schedule": schedule,
        })

        self.assertTrue(policy.is_allowed_at(
            datetime(2026, 12, 7, 2, 15, tzinfo=timezone.utc)
        ))
        self.assertFalse(policy.is_allowed_at(
            datetime(2026, 12, 7, 2, 30, tzinfo=timezone.utc)
        ))

    def test_rejects_malformed_schedule_and_negative_quota(self):
        data = make_policy().to_dict()
        data["weekly_schedule"][0].pop()
        with self.assertRaises(ValueError):
            AgentPolicy.from_dict(data)

        data = make_policy().to_dict()
        data["weekday_quota_minutes"] = -1
        with self.assertRaises(ValueError):
            AgentPolicy.from_dict(data)

    def test_parses_backend_policy_envelope_with_int_schedule_matrix(self):
        envelope = make_backend_policy_envelope(
            weekday_limit_min=90,
            weekend_limit_min=150,
            allowed_bit=0,
            version=3,
        )
        envelope["policy"]["schedule_matrix"][0][18] = 1

        policy = AgentPolicy.from_backend_payload(envelope)

        self.assertEqual(policy.policy_id, "pol_backend_001")
        self.assertEqual(policy.version, 3)
        self.assertEqual(policy.weekday_quota_minutes, 90)
        self.assertEqual(policy.weekend_quota_minutes, 150)
        self.assertEqual(policy.child_id, "child_001")
        self.assertEqual(len(policy.app_rules), 1)
        self.assertEqual(policy.blocked_web_categories, ("adult", "gambling"))
        self.assertTrue(policy.safe_search_enabled)
        self.assertTrue(policy.is_allowed_at(
            datetime(2026, 12, 7, 2, 15, tzinfo=timezone.utc)
        ))
        self.assertFalse(policy.is_allowed_at(
            datetime(2026, 12, 7, 2, 30, tzinfo=timezone.utc)
        ))

    def test_rejects_invalid_backend_schedule_matrix_values(self):
        envelope = make_backend_policy_envelope()
        envelope["policy"]["schedule_matrix"][0][0] = 2
        with self.assertRaises(ValueError):
            AgentPolicy.from_backend_payload(envelope)


class ActivityStateTests(unittest.TestCase):
    def test_classifies_locked_before_idle_or_active(self):
        self.assertEqual(classify_device_state(0, locked=True), "locked")

    def test_idle_threshold_is_five_minutes(self):
        self.assertEqual(classify_device_state(299, locked=False), "active")
        self.assertEqual(classify_device_state(300, locked=False), "idle")


class EventStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = EventStore(
            os.path.join(self.temp_dir.name, "agent.sqlite3"),
            device_id="device-test",
            child_id="child-test",
        )

    def tearDown(self):
        self.store.close()
        self.temp_dir.cleanup()

    def test_persists_daily_usage_and_policy_with_integrity(self):
        now = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        self.store.record_usage(now.date(), "browser.exe", 45, now)
        self.store.record_usage(now.date(), "code.exe", 15, now)
        self.store.save_policy(
            make_policy().to_dict(),
            now,
            policy_version=4,
            integrity={"checksum": "abc", "signature_verified": True},
        )

        self.assertEqual(self.store.daily_usage_seconds(now.date()), 60)
        self.assertEqual(
            self.store.daily_usage_by_app(now.date()),
            {"browser.exe": 45, "code.exe": 15},
        )
        self.assertEqual(self.store.load_policy()["policy_id"], "policy-test")
        record = self.store.load_policy_record()
        self.assertEqual(record["policy_version"], 4)
        self.assertTrue(record["integrity"]["signature_verified"])

    def test_pending_events_are_retained_until_marked_synced(self):
        now = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        self.store.log_event("device_state", now, subject="active")

        pending = self.store.pending_events()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["device_id"], "device-test")

        self.store.mark_events_synced([pending[0]["event_id"]], now)
        self.assertEqual(self.store.pending_events(), [])

    def test_prune_synced_events_deletes_old_synced_only(self):
        old_time = datetime(2026, 10, 1, 10, tzinfo=timezone.utc)
        recent_time = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        self.store.log_event("device_state", old_time, subject="active")
        self.store.log_event("device_state", recent_time, subject="idle")

        pending = self.store.pending_events()
        self.store.mark_events_synced([pending[0]["event_id"]], synced_at=old_time)

        pruned = self.store.prune_synced_events(older_than_days=30, now=recent_time)
        self.assertEqual(pruned, 1)
        self.assertEqual(len(self.store.pending_events()), 1)

    def test_clear_all_events_removes_event_cache_without_resetting_quota(self):
        now = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        self.store.log_event("device_state", now, subject="active")
        self.store.record_usage(now.date(), "browser.exe", 45, now)

        deleted = self.store.clear_all_events()

        self.assertGreaterEqual(deleted, 1)
        self.assertEqual(self.store.pending_events(), [])
        self.assertEqual(self.store.daily_usage_seconds(now.date()), 45)

    def test_deduplicates_an_event_key(self):
        now = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)

        self.assertTrue(self.store.log_event(
            "quota_reached", now, dedupe_key="quota:today"
        ))
        self.assertFalse(self.store.log_event(
            "quota_reached", now, dedupe_key="quota:today"
        ))
        self.assertEqual(len(self.store.pending_events()), 1)


class AgentServiceTests(unittest.TestCase):
    def setUp(self):
        print_patcher = mock.patch("builtins.print")
        print_patcher.start()
        self.addCleanup(print_patcher.stop)
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = EventStore(os.path.join(self.temp_dir.name, "agent.sqlite3"))
        self.policy = make_policy()

    def tearDown(self):
        self.store.close()
        self.temp_dir.cleanup()

    def make_service(self, samples, policy_source=None, backend_url=""):
        return AgentService(
            self.store,
            SequenceActivitySource(*samples),
            policy_source=policy_source or mock.Mock(fetch=mock.Mock(
                return_value=self.policy
            )),
            backend_url=backend_url,
            poll_seconds=10,
        )

    def test_counts_only_elapsed_active_foreground_time(self):
        start = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        service = self.make_service([
            ActivitySample("active", "browser.exe", 1),
            ActivitySample("idle", None, 300),
            ActivitySample("idle", None, 310),
        ])

        service.poll_once(start)
        service.poll_once(start + timedelta(seconds=10))
        service.poll_once(start + timedelta(seconds=20))

        self.assertEqual(self.store.daily_usage_seconds(
            self.policy.local_date(start)
        ), 10)

    def test_emits_warning_quota_and_grace_events_once(self):
        start = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        policy = make_policy(weekday_quota=1)
        service = self.make_service(
            [ActivitySample("active", "browser.exe", 1)] * 3
        )
        service.policy = policy

        self.store.record_usage(
            policy.local_date(start), "browser.exe", 1, start
        )
        service._evaluate_policy(
            ActivitySample("active", "browser.exe", 1), start
        )
        self.store.record_usage(
            policy.local_date(start), "browser.exe", 59, start
        )
        service._evaluate_policy(
            ActivitySample("active", "browser.exe", 1),
            start + timedelta(seconds=60),
        )
        self.store.record_usage(
            policy.local_date(start), "browser.exe", 60, start
        )
        service._evaluate_policy(
            ActivitySample("active", "browser.exe", 1),
            start + timedelta(seconds=120),
        )

        service._evaluate_policy(
            ActivitySample("active", "browser.exe", 1),
            start + timedelta(seconds=121),
        )
        events = self.store.pending_events()
        event_types = [event["type"] for event in events]
        self.assertIn("quota_reached", event_types)
        self.assertIn("grace_period_started", event_types)
        self.assertIn("grace_period_elapsed", event_types)
        self.assertEqual(event_types.count("grace_period_elapsed"), 1)

    def test_emits_each_configured_remaining_time_warning_once(self):
        start = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        policy = make_policy(weekday_quota=120)
        service = self.make_service([ActivitySample("active", "browser.exe", 1)])
        service.policy = policy

        for elapsed in (6600, 300, 240):
            self.store.record_usage(
                policy.local_date(start), "browser.exe", elapsed, start
            )
            service._evaluate_policy(
                ActivitySample("active", "browser.exe", 1), start
            )

        warnings = [
            event for event in self.store.pending_events()
            if event["type"] == "usage_warning"
        ]
        self.assertEqual(
            [event["remaining_minutes"] for event in warnings],
            [10, 5, 1],
        )
        service._evaluate_policy(
            ActivitySample("active", "browser.exe", 1), start
        )
        self.assertEqual(
            len([
                event for event in self.store.pending_events()
                if event["type"] == "usage_warning"
            ]),
            3,
        )

    def test_logs_schedule_restriction_once_per_half_hour_slot(self):
        start = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        policy = make_policy(allowed=False)
        service = self.make_service([ActivitySample("active", "browser.exe", 1)])
        service.policy = policy
        sample = ActivitySample("active", "browser.exe", 1)

        service._evaluate_policy(sample, start)
        service._evaluate_policy(sample, start + timedelta(seconds=5))

        self.assertEqual(
            [
                event["type"] for event in self.store.pending_events()
            ].count("schedule_closed"),
            1,
        )

    def test_backend_failure_keeps_events_queued_for_later(self):
        now = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        service = self.make_service(
            [ActivitySample("active", "browser.exe", 1)],
            backend_url="https://backend.test/events",
        )
        with mock.patch(
            "agent.service.agent_service.requests.post",
            side_effect=requests.exceptions.ConnectionError("offline"),
        ):
            service.poll_once(now)

        self.assertGreater(len(self.store.pending_events()), 0)

    def test_sync_marks_events_after_successful_backend_response(self):
        now = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        service = self.make_service(
            [ActivitySample("active", "browser.exe", 1)],
            backend_url="https://backend.test/events",
        )
        response = mock.Mock(status_code=200)
        with mock.patch(
            "agent.service.agent_service.requests.post",
            return_value=response,
        ) as post:
            service.poll_once(now)

        post.assert_called_once()
        self.assertEqual(self.store.pending_events(), [])

    def test_refresh_failure_keeps_cached_policy(self):
        now = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        self.store.save_policy(self.policy.to_dict(), now)
        service = self.make_service(
            [ActivitySample("active", "browser.exe", 1)],
            policy_source=mock.Mock(
                fetch=mock.Mock(side_effect=requests.exceptions.Timeout("offline"))
            ),
        )

        service.poll_once(now)

        self.assertEqual(service.policy.policy_id, "policy-test")
        event_types = [event["type"] for event in self.store.pending_events()]
        self.assertIn("policy_fetch_failed", event_types)

    def test_backend_failure_uses_local_policy_when_no_cache_exists(self):
        now = datetime(2026, 12, 7, 10, tzinfo=timezone.utc)
        policy_filename = os.path.join(self.temp_dir.name, "policy.json")
        with open(policy_filename, "w", encoding="utf-8") as file:
            json.dump(self.policy.to_dict(), file)
        service = self.make_service(
            [ActivitySample("active", "browser.exe", 1)],
            policy_source=PolicySource(
                api_url="https://backend.test/policy",
                policy_file=policy_filename,
            ),
        )

        with mock.patch(
            "agent.service.agent_service.requests.get",
            side_effect=requests.exceptions.ConnectionError("offline"),
        ):
            service.poll_once(now)

        self.assertEqual(service.policy.policy_id, "policy-test")
        self.assertEqual(
            self.store.load_policy()["policy_id"],
            "policy-test",
        )


class PolicySourceTests(unittest.TestCase):
    def test_reads_policy_from_local_file(self):
        with tempfile.TemporaryDirectory() as directory:
            filename = os.path.join(directory, "policy.json")
            with open(filename, "w", encoding="utf-8") as file:
                json.dump(make_policy().to_dict(), file)

            policy = PolicySource(policy_file=filename).fetch()

        self.assertEqual(policy.policy_id, "policy-test")

    def test_project_example_policy_is_valid(self):
        example_file = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "policy.example.json",
        )
        policy = PolicySource(policy_file=example_file).fetch()

        self.assertEqual(policy.policy_id, "policy_demo")
        self.assertTrue(all(len(day) == 48 for day in policy.weekly_schedule))

    @mock.patch("agent.service.agent_service.requests.get")
    def test_fetches_and_validates_policy_from_backend(self, get):
        response = mock.Mock()
        response.json.return_value = make_policy().to_dict()
        get.return_value = response

        policy = PolicySource(api_url="https://backend.test/policy").fetch()

        get.assert_called_once_with("https://backend.test/policy", timeout=3)
        response.raise_for_status.assert_called_once_with()
        self.assertEqual(policy.policy_id, "policy-test")


if __name__ == "__main__":
    unittest.main()
