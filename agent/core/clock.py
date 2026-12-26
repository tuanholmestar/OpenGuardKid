"""Monotonic clock with server-time anchoring for usage measurement.

The Windows Agent must measure elapsed usage time independently of the
system wall clock, because a child (or malware) could roll the system clock
forward/backward to extend or shrink quota. ``time.monotonic()`` is
guaranteed to never go backwards and is not affected by system clock updates,
so it is the source of truth for measuring intervals between Agent polls.

The Agent anchors the monotonic clock to the server wall-clock time received
in each heartbeat response. On reboot the monotonic clock restarts from zero,
which is detected (monotonic now < last anchor monotonic) and the anchor is
cleared so the next heartbeat re-anchors. Wall-clock timestamps used for event
records come from ``datetime.now(timezone.utc)``; only *durations* are measured
with the monotonic clock.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

# Maximum tolerated drift between the monotonic-derived wall estimate and the
# actual system wall clock before we flag a clock-anomaly event. 30 seconds is
# the same bound the project requires for usage-counting accuracy.
CLOCK_ANOMALY_THRESHOLD_SECONDS = 30.0

# If the monotonic clock appears to have gone backwards by more than this, we
# treat it as a reboot/restart (monotonic restarts near zero) rather than a
# malicious adjustment.
MONOTONIC_REBOOT_GAP_SECONDS = 60.0


@dataclass
class ClockAnchor:
    """A single anchor point tying monotonic time to server wall-clock time."""

    monotonic: float
    server_time: datetime  # timezone-aware UTC


class MonotonicClock:
    """Combine monotonic interval measurement with server-time anchoring.

    Usage:
        clock = MonotonicClock()
        # at each poll start:
        t0 = clock.mark()                       # opaque monotonic handle
        ... do work ...
        elapsed = clock.elapsed_since(t0)       # seconds, immune to clock changes
        # when a heartbeat returns server_time:
        clock.anchor_server_time("2026-...Z")
        # best current wall-clock estimate:
        now = clock.now_wall()
    """

    def __init__(self) -> None:
        self._anchors: list[ClockAnchor] = []
        self._last_mark: Optional[float] = None

    # ------------------------------------------------------------------ marks
    def mark(self) -> float:
        """Return a monotonic time handle (seconds)."""
        return time.monotonic()

    def elapsed_since(self, mark: float) -> float:
        """Seconds elapsed since ``mark``. Always >= 0, immune to wall-clock changes."""
        now_mono = time.monotonic()
        if now_mono < mark:
            # Monotonic restarted (reboot) — treat elapsed as 0 rather than
            # a negative/garbage interval.
            return 0.0
        return now_mono - mark

    # ------------------------------------------------------ server anchoring
    def anchor_server_time(self, server_time_iso: str) -> None:
        """Anchor monotonic time to the server wall-clock time from a heartbeat."""
        try:
            server_time = _parse_iso(server_time_iso)
        except ValueError:
            return
        if server_time.tzinfo is None:
            server_time = server_time.replace(tzinfo=timezone.utc)
        self._anchors.append(
            ClockAnchor(monotonic=time.monotonic(), server_time=server_time)
        )
        # Keep only the most recent anchor; older ones are superseded.
        if len(self._anchors) > 1:
            self._anchors = self._anchors[-1:]

    def clear_anchor(self) -> None:
        """Drop the server-time anchor (e.g. after reboot or prolonged disconnect)."""
        self._anchors = []

    def has_anchor(self) -> bool:
        return bool(self._anchors)

    # ---------------------------------------------------------- wall estimate
    def now_wall(self) -> datetime:
        """Best estimate of current wall-clock time (UTC, timezone-aware).

        Falls back to ``datetime.now(timezone.utc)`` when no server anchor
        exists (e.g. before first successful heartbeat or after reboot).
        """
        if not self._anchors:
            return datetime.now(timezone.utc)
        anchor = self._anchors[-1]
        mono_now = time.monotonic()
        if mono_now < anchor.monotonic:
            # Monotonic restarted (reboot): anchor is stale; clear and fall back.
            self.clear_anchor()
            return datetime.now(timezone.utc)
        elapsed = mono_now - anchor.monotonic
        return anchor.server_time + __import__("datetime").timedelta(seconds=elapsed)

    # ---------------------------------------------------------- anomaly detection
    def detect_anomaly(self, wall_now: datetime) -> Optional[str]:
        """Compare the monotonic-derived wall estimate against the system clock.

        Returns a human-readable anomaly description if the system clock has
        jumped by more than ``CLOCK_ANOMALY_THRESHOLD_SECONDS`` relative to the
        server-anchored estimate, or ``None`` when everything is consistent.
        """
        if not self._anchors:
            return None
        anchor = self._anchors[-1]
        mono_now = time.monotonic()
        if mono_now < anchor.monotonic:
            return "system_reboot_or_monotonic_restart"
        estimated = anchor.server_time + __import__("datetime").timedelta(
            seconds=mono_now - anchor.monotonic
        )
        delta = abs((wall_now - estimated).total_seconds())
        if delta > CLOCK_ANOMALY_THRESHOLD_SECONDS:
            direction = "forward" if wall_now > estimated else "backward"
            return f"system_clock_{direction}_by_{int(delta)}s"
        return None


def _parse_iso(value: str) -> datetime:
    """Parse an ISO-8601 timestamp, tolerating a trailing 'Z'."""
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    return dt


def monotonic_now() -> float:
    """Convenience: current monotonic time in seconds."""
    return time.monotonic()
