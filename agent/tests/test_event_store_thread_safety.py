"""Regression tests for SQLite cross-thread safety of EventStore.

These tests verify that an EventStore created in one thread can be used
safely from other threads, that concurrent writes do not lose or duplicate
events, that reads reflect concurrent writes, and that close() does not leak
the owning connection.
"""

import sqlite3
import threading
from datetime import date, datetime, timezone

import pytest

from agent.storage.event_store import EventStore


def _utcnow():
    return datetime.now(timezone.utc)


def test_store_created_in_thread_a_can_be_used_by_thread_b(tmp_path):
    """Thread A creates the store; thread B writes; results verified as data."""
    result = {}

    def run_in_thread_a():
        store = EventStore(
            str(tmp_path / "agent.sqlite3"), device_id="dev_a", child_id="child_a"
        )

        def write_in_thread_b():
            now = _utcnow()
            result["ok"] = store.log_event(
                "device_state", now, subject="active", duration_sec=5
            )
            result["pending_count"] = len(store.pending_events())
            rows = store.pending_events()
            if rows:
                result["subject"] = rows[0]["subject"]

        b = threading.Thread(target=write_in_thread_b)
        b.start()
        b.join()

        store.close()
        result["closed"] = True

    a = threading.Thread(target=run_in_thread_a)
    a.start()
    a.join()

    assert result["ok"] is True
    assert result["pending_count"] == 1
    assert result["subject"] == "active"
    assert result.get("closed") is True

    # Read back from the main thread (per-op connection) confirms the
    # cross-thread write landed and persisted.
    store2 = EventStore(
        str(tmp_path / "agent.sqlite3"), device_id="dev_a", child_id="child_a"
    )
    try:
        rows = store2.pending_events()
        assert len(rows) == 1
        assert rows[0]["subject"] == "active"
    finally:
        store2.close()


def test_many_threads_write_events_concurrently_without_loss_or_cross_thread_error(tmp_path):
    """N threads writing M events each must preserve every event exactly once."""
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev_c", child_id="child_c")
    thread_count = 8
    events_per_thread = 25
    barrier = threading.Barrier(thread_count)
    errors = []

    def worker(idx):
        try:
            barrier.wait()
            for i in range(events_per_thread):
                dedupe = f"t{idx}-e{i}"
                assert store.log_event(
                    "app_usage",
                    _utcnow(),
                    subject=f"app_{idx}",
                    duration_sec=1,
                    dedupe_key=dedupe,
                ) is True
        except Exception as exc:  # pragma: no cover - defensive
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(thread_count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, f"cross-thread or write errors: {errors}"

    pending = store.pending_events(limit=10000)
    assert len(pending) == thread_count * events_per_thread, pending

    # Every row has a distinct autoincrement id: no duplicate rows.
    ids = [row["event_id"] for row in pending]
    assert len(ids) == len(set(ids))

    store.close()


def test_read_usage_policy_and_state_from_another_thread(tmp_path):
    """Usage reads, policy reads/writes and state reads/writes work cross-thread."""
    store = EventStore(
        str(tmp_path / "agent.sqlite3"), device_id="dev_d", child_id="child_d"
    )
    now = _utcnow()
    today = now.date()

    store.record_usage(today, "browser.exe", 120, now)
    store.save_policy({"policy_id": "pol-1", "version": 1}, now, policy_version=1)
    store.set_state("last_poll", "2026-12-28T09:00:00Z")

    results = {}
    errors = []

    def read_in_thread_b():
        try:
            results["usage"] = store.daily_usage_seconds(today)
            results["by_app"] = store.daily_usage_by_app(today)
            results["policy"] = store.load_policy()
            results["policy_version"] = store.load_policy_version()
            results["policy_record"] = store.load_policy_record()
            results["state"] = store.get_state("last_poll")
        except Exception as exc:  # pragma: no cover - defensive
            errors.append(exc)

    reader = threading.Thread(target=read_in_thread_b)
    reader.start()
    reader.join()

    assert not errors, f"read errors: {errors}"
    assert results["usage"] == 120
    assert results["by_app"] == {"browser.exe": 120}
    assert results["policy"]["policy_id"] == "pol-1"
    assert results["policy_version"] == 1
    assert results["policy_record"]["policy_version"] == 1
    assert results["state"] == "2026-12-28T09:00:00Z"

    store.close()


def test_dedup_and_no_spurious_duplicates_across_threads(tmp_path):
    """Same dedupe key written concurrently yields exactly one event."""
    store = EventStore(
        str(tmp_path / "agent.sqlite3"), device_id="dev_e", child_id="child_e"
    )
    barrier = threading.Barrier(5)
    errors = []

    def worker():
        try:
            barrier.wait()
            for _ in range(10):
                store.log_event("quota_reached", _utcnow(), dedupe_key="quota:today")
        except Exception as exc:  # pragma: no cover - defensive
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, f"errors: {errors}"
    pending = store.pending_events()
    assert len(pending) == 1, pending

    store.close()


def test_close_closes_owner_connection_without_leaking_per_op_connections(tmp_path):
    """close() closes the owning connection; per-op connections still open/close cleanly."""
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev_f", child_id="child_f")
    store.log_event("device_state", _utcnow(), subject="x")

    store.close()

    # Owning connection is closed after close().
    with pytest.raises(sqlite3.ProgrammingError):
        store.connection.execute("SELECT 1")

    # Per-op connections remain usable after close (no leak dependence on owner).
    assert store.log_event("device_state", _utcnow(), subject="y") is True
    # Both the pre-close and post-close events are present.
    assert len(store.pending_events()) == 2

    store.close()
