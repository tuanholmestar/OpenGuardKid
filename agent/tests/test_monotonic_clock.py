"""Tests for the monotonic clock with server-time anchoring (F1.5)."""

from datetime import datetime, timedelta, timezone

import pytest

from agent.core.clock import (
    CLOCK_ANOMALY_THRESHOLD_SECONDS,
    MONOTONIC_REBOOT_GAP_SECONDS,
    MonotonicClock,
    monotonic_now,
)


def _utc(iso_or_offset_seconds: str | int) -> datetime:
    if isinstance(iso_or_offset_seconds, str):
        return datetime.fromisoformat(iso_or_offset_seconds.replace("Z", "+00:00"))
    return datetime.now(timezone.utc) + timedelta(seconds=iso_or_offset_seconds)


class TestMonotonicClockBasics:
    def test_mark_and_elapsed_positive(self):
        clock = MonotonicClock()
        mark = clock.mark()
        elapsed = clock.elapsed_since(mark)
        assert elapsed >= 0.0

    def test_elapsed_is_monotonic_immune_to_wall(self):
        clock = MonotonicClock()
        mark = clock.mark()
        first = clock.elapsed_since(mark)
        second = clock.elapsed_since(mark)
        # Elapsed must not decrease between calls (monotonic).
        assert second >= first

    def test_elapsed_after_monotonic_restart_is_zero_not_negative(self):
        clock = MonotonicClock()
        mark = clock.mark()
        # Simulate monotonic restarting near zero (reboot).
        with patch_monotonic(0.001):
            elapsed = clock.elapsed_since(mark)
            assert elapsed == 0.0

    def test_now_wall_falls_back_to_system_when_no_anchor(self):
        clock = MonotonicClock()
        before = datetime.now(timezone.utc)
        now = clock.now_wall()
        after = datetime.now(timezone.utc)
        assert before <= now <= after
        assert not clock.has_anchor()

    def test_anchor_server_time_sets_anchor(self):
        clock = MonotonicClock()
        server_time = _utc(0)
        clock.anchor_server_time(server_time.isoformat())
        assert clock.has_anchor() is True

    def test_clear_anchor(self):
        clock = MonotonicClock()
        clock.anchor_server_time(_utc(0).isoformat())
        clock.clear_anchor()
        assert clock.has_anchor() is False


class TestMonotonicClockWallEstimate:
    def test_now_wall_advances_with_monotonic_after_anchor(self):
        clock = MonotonicClock()
        server_time = _utc(0)
        clock.anchor_server_time(server_time.isoformat())
        anchor_mono = time_monotonic_snapshot()
        with patch_monotonic(anchor_mono + 10.0):
            estimated = clock.now_wall()
        expected = server_time + timedelta(seconds=10.0)
        assert abs((estimated - expected).total_seconds()) < 1.0

    def test_now_wall_clears_anchor_on_reboot(self):
        clock = MonotonicClock()
        clock.anchor_server_time(_utc(0).isoformat())
        # Monotonic restarts near zero after reboot.
        with patch_monotonic(0.001):
            now = clock.now_wall()
        assert clock.has_anchor() is False
        # Fallback uses system time; allow a small tolerance for test timing.
        before = datetime.now(timezone.utc) - timedelta(seconds=2)
        after = datetime.now(timezone.utc) + timedelta(seconds=2)
        assert before <= now <= after


class TestMonotonicClockAnomalyDetection:
    def test_no_anomaly_when_clock_consistent(self):
        clock = MonotonicClock()
        server_time = _utc(0)
        clock.anchor_server_time(server_time.isoformat())
        anchor_mono = time_monotonic_snapshot()
        # System clock matches the monotonic-derived estimate.
        with patch_monotonic(anchor_mono + 5.0):
            wall_now = server_time + timedelta(seconds=5.0)
            assert clock.detect_anomaly(wall_now) is None

    def test_detect_clock_forward(self):
        clock = MonotonicClock()
        server_time = _utc(0)
        clock.anchor_server_time(server_time.isoformat())
        anchor_mono = time_monotonic_snapshot()
        # System clock jumped forward well beyond threshold.
        with patch_monotonic(anchor_mono + 5.0):
            wall_now = server_time + timedelta(seconds=5.0 + CLOCK_ANOMALY_THRESHOLD_SECONDS + 5.0)
            anomaly = clock.detect_anomaly(wall_now)
        assert anomaly is not None
        assert "forward" in anomaly

    def test_detect_clock_backward(self):
        clock = MonotonicClock()
        server_time = _utc(0)
        clock.anchor_server_time(server_time.isoformat())
        anchor_mono = time_monotonic_snapshot()
        # System clock rolled back beyond threshold.
        with patch_monotonic(anchor_mono + 5.0):
            wall_now = server_time - timedelta(seconds=CLOCK_ANOMALY_THRESHOLD_SECONDS + 5.0)
            anomaly = clock.detect_anomaly(wall_now)
        assert anomaly is not None
        assert "backward" in anomaly

    def test_no_anomaly_within_threshold(self):
        clock = MonotonicClock()
        server_time = _utc(0)
        clock.anchor_server_time(server_time.isoformat())
        anchor_mono = time_monotonic_snapshot()
        # Small drift within the allowed threshold is not an anomaly.
        with patch_monotonic(anchor_mono + 5.0):
            wall_now = server_time + timedelta(seconds=5.0 + 10.0)  # 10s drift < 30s threshold
            assert clock.detect_anomaly(wall_now) is None

    def test_reboot_detected_as_anomaly(self):
        clock = MonotonicClock()
        clock.anchor_server_time(_utc(0).isoformat())
        with patch_monotonic(0.001):
            anomaly = clock.detect_anomaly(datetime.now(timezone.utc))
        assert anomaly == "system_reboot_or_monotonic_restart"


def time_monotonic_snapshot() -> float:
    import time

    return time.monotonic()


def patch_monotonic(value: float):
    from unittest.mock import patch

    return patch("time.monotonic", return_value=value)
