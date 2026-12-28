"""Configurable 20-20-20 eye-break reminder for OpenGuard Kids Windows Agent.

Accumulates only active screen-time seconds, pauses/resets cleanly when the
workstation is idle (>= 5 minutes) or locked, supports bounded snoozes, and is
strictly non-blocking (never terminates processes or blocks emergency access).
"""

from dataclasses import dataclass
from typing import Optional

from agent.core.activity import IDLE_THRESHOLD_SECONDS

MIN_INTERVAL_MINUTES = 5
MAX_INTERVAL_MINUTES = 120
DEFAULT_INTERVAL_MINUTES = 20
DEFAULT_BREAK_SECONDS = 20
DEFAULT_SNOOZE_MINUTES = 5
DEFAULT_MAX_SNOOZES = 2


@dataclass(frozen=True)
class EyeBreakEvent:
    """Gentle non-blocking eye-break reminder payload."""

    title: str
    message: str
    interval_minutes: int
    break_seconds: int
    active_seconds: float
    snooze_count: int
    snoozes_remaining: int


class EyeBreakReminder:
    """Tracks continuous active screen time and emits gentle 20-20-20 eye-break reminders."""

    def __init__(
        self,
        *,
        interval_minutes: int = DEFAULT_INTERVAL_MINUTES,
        break_seconds: int = DEFAULT_BREAK_SECONDS,
        snooze_minutes: int = DEFAULT_SNOOZE_MINUTES,
        max_snoozes: int = DEFAULT_MAX_SNOOZES,
        enabled: bool = True,
        idle_reset_seconds: int = IDLE_THRESHOLD_SECONDS,
    ) -> None:
        self._validate_params(
            interval_minutes=interval_minutes,
            break_seconds=break_seconds,
            snooze_minutes=snooze_minutes,
            max_snoozes=max_snoozes,
            idle_reset_seconds=idle_reset_seconds,
        )
        self.interval_minutes: int = int(interval_minutes)
        self.break_seconds: int = int(break_seconds)
        self.snooze_minutes: int = int(snooze_minutes)
        self.max_snoozes: int = int(max_snoozes)
        self.enabled: bool = bool(enabled)
        self.idle_reset_seconds: int = int(idle_reset_seconds)

        self.active_seconds: float = 0.0
        self.snooze_count: int = 0
        self.reminder_emitted: bool = False
        self._target_seconds: float = float(self.interval_minutes * 60)

    @staticmethod
    def _validate_params(
        *,
        interval_minutes: int,
        break_seconds: int,
        snooze_minutes: int,
        max_snoozes: int,
        idle_reset_seconds: int,
    ) -> None:
        if not (MIN_INTERVAL_MINUTES <= int(interval_minutes) <= MAX_INTERVAL_MINUTES):
            raise ValueError(
                f"interval_minutes must be between {MIN_INTERVAL_MINUTES} and {MAX_INTERVAL_MINUTES}."
            )
        if int(break_seconds) < 5:
            raise ValueError("break_seconds must be at least 5.")
        if int(snooze_minutes) < 1:
            raise ValueError("snooze_minutes must be at least 1.")
        if int(max_snoozes) < 0:
            raise ValueError("max_snoozes must be >= 0.")
        if int(idle_reset_seconds) < 60:
            raise ValueError("idle_reset_seconds must be at least 60.")

    @property
    def can_snooze(self) -> bool:
        return self.enabled and self.snooze_count < self.max_snoozes

    @property
    def snoozes_remaining(self) -> int:
        return max(0, self.max_snoozes - self.snooze_count)

    @property
    def is_reminder_due(self) -> bool:
        return self.enabled and self.reminder_emitted

    @property
    def seconds_until_next_break(self) -> float:
        if not self.enabled:
            return 0.0
        return max(0.0, self._target_seconds - self.active_seconds)

    def configure(
        self,
        *,
        interval_minutes: Optional[int] = None,
        break_seconds: Optional[int] = None,
        snooze_minutes: Optional[int] = None,
        max_snoozes: Optional[int] = None,
        enabled: Optional[bool] = None,
    ) -> None:
        """Update reminder configuration safely at runtime."""
        new_interval = self.interval_minutes if interval_minutes is None else int(interval_minutes)
        new_break = self.break_seconds if break_seconds is None else int(break_seconds)
        new_snooze = self.snooze_minutes if snooze_minutes is None else int(snooze_minutes)
        new_max_snoozes = self.max_snoozes if max_snoozes is None else int(max_snoozes)
        self._validate_params(
            interval_minutes=new_interval,
            break_seconds=new_break,
            snooze_minutes=new_snooze,
            max_snoozes=new_max_snoozes,
            idle_reset_seconds=self.idle_reset_seconds,
        )
        interval_changed = new_interval != self.interval_minutes
        self.interval_minutes = new_interval
        self.break_seconds = new_break
        self.snooze_minutes = new_snooze
        self.max_snoozes = new_max_snoozes
        if enabled is not None:
            self.enabled = bool(enabled)
        if interval_changed and self.snooze_count == 0:
            self._target_seconds = float(self.interval_minutes * 60)

    def reset(self) -> None:
        """Reset active timer, snooze count, and emitted state after rest or acknowledgment."""
        self.active_seconds = 0.0
        self.snooze_count = 0
        self.reminder_emitted = False
        self._target_seconds = float(self.interval_minutes * 60)

    def acknowledge_break(self) -> None:
        """Acknowledge that the eye break was taken and restart the active-time counter."""
        self.reset()

    def snooze(self) -> bool:
        """Delay the current reminder by `snooze_minutes` up to `max_snoozes` times."""
        if not self.can_snooze:
            return False
        self.snooze_count += 1
        self.reminder_emitted = False
        self._target_seconds = self.active_seconds + float(self.snooze_minutes * 60)
        return True

    def record_activity(
        self,
        state: str,
        elapsed_seconds: float,
        *,
        idle_seconds: float = 0.0,
    ) -> Optional[EyeBreakEvent]:
        """Advance active-time counter and return an EyeBreakEvent once when a break is due.

        Strictly non-blocking. Pauses and resets cleanly when idle >= 5 minutes or locked.
        """
        if not self.enabled:
            return None

        normalized_state = (state or "").strip().lower()
        if normalized_state in ("idle", "locked") or float(idle_seconds) >= self.idle_reset_seconds:
            if self.active_seconds > 0.0 or self.reminder_emitted or self.snooze_count > 0:
                self.reset()
            return None

        if normalized_state != "active" or elapsed_seconds <= 0:
            return None

        self.active_seconds += float(elapsed_seconds)
        if self.active_seconds >= self._target_seconds and not self.reminder_emitted:
            self.reminder_emitted = True
            return EyeBreakEvent(
                title="OpenGuard Kids — Nghỉ mắt 20-20-20",
                message=(
                    f"Bé đã dùng máy {self.interval_minutes} phút rồi! "
                    f"Hãy nhìn xa 6 mét trong {self.break_seconds} giây để bảo vệ mắt nhé!"
                ),
                interval_minutes=self.interval_minutes,
                break_seconds=self.break_seconds,
                active_seconds=self.active_seconds,
                snooze_count=self.snooze_count,
                snoozes_remaining=self.snoozes_remaining,
            )

        return None
