"""Core runtime service for TV1 Windows Agent: screen-time tracking, quota/schedule
evaluation, process enforcement, DNS policy sync, SQLite offline cache/outbox,
and Backend heartbeat + policy + event + command sync."""

import asyncio
import json
import threading
from datetime import date, datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple, Union
from zoneinfo import ZoneInfo

import requests

from agent.config import ENV_PRODUCTION, AgentConfig, load_child_id
from agent.core.activity import ActivitySample
from agent.core.app_groups import AppGroupBudgetTracker, AppGroupRule
from agent.core.clock import MonotonicClock, monotonic_now
from agent.core.dns_proxy import (
    DNSPolicyFilter,
    check_adapter_dns_status,
    flush_dns_cache,
)
from agent.core.eye_break import EyeBreakReminder
from agent.core.http_client import HTTPClient
from agent.core.logging import get_logger
from agent.core.policy import (
    GRACE_PERIOD_SECONDS,
    WARNINGS_MINUTES,
    AgentPolicy,
    parse_policy,
)
from agent.core.process_controller import (
    PROTECTED_PROCESSES,
    EnforcementAction,
    ProcessController,
)
from agent.service.backend_sync import (
    CommandState,
    acknowledge_command,
    fetch_app_groups,
    fetch_device_access_requests,
    parse_iso_utc,
    upload_pending_events,
)
from agent.service.heartbeat import HeartbeatResult, send_heartbeat
from agent.service.ws_agent_client import UrgentCommand, WebSocketAgentClient
from agent.service.policy_sync import (
    PolicySyncResult,
    fetch_active_policy,
    verify_and_parse_agent_policy,
)
from agent.storage.event_store import EventStore
from agent.tray.tray_app import NotificationDispatcher, TrayStatusSnapshot

logger = get_logger("agent_service")


class PolicySource:
    """Synchronous policy loader supporting direct HTTP endpoint or local JSON fallback."""

    def __init__(self, api_url: str = "", policy_file: str = ""):
        self.api_url = api_url.strip()
        self.policy_file = policy_file.strip()

    def fetch(self) -> Optional[AgentPolicy]:
        if self.api_url:
            response = requests.get(self.api_url, timeout=3)
            response.raise_for_status()
            return parse_policy(response.json())
        return self.fetch_local()

    def fetch_local(self) -> Optional[AgentPolicy]:
        if self.policy_file:
            with open(self.policy_file, encoding="utf-8") as file:
                return parse_policy(json.load(file))
        return None


class AgentService:
    """Coordinates activity sampling, quota/schedule rules, enforcement, SQLite storage, and sync."""

    def __init__(
        self,
        store: EventStore,
        activity_source: Any,
        policy_source: Optional[PolicySource] = None,
        backend_url: str = "",
        poll_seconds: int = 10,
        policy_refresh_seconds: int = 60,
        *,
        config: Optional[AgentConfig] = None,
        http_client: Optional[HTTPClient] = None,
        device_token_provider: Optional[Callable[[], Optional[str]]] = None,
        heartbeat_interval_seconds: int = 60,
        process_controller: Optional[ProcessController] = None,
        dns_filter: Optional[DNSPolicyFilter] = None,
        dns_cache_flusher: Optional[Callable[[], bool]] = None,
        notifier: Optional[NotificationDispatcher] = None,
        access_status_check_seconds: int = 30,
        eye_break_reminder: Optional[EyeBreakReminder] = None,
        expected_system_dns: Optional[str] = None,
        dns_interface_name: Optional[str] = None,
        dns_tamper_check_seconds: int = 60,
        dns_status_checker: Optional[Callable[[str, str], Dict[str, Any]]] = None,
        app_group_tracker: Optional[AppGroupBudgetTracker] = None,
    ):
        self.store = store
        self.activity_source = activity_source
        self.policy_source = policy_source or PolicySource()
        self.backend_url = backend_url.strip()
        self.poll_seconds = poll_seconds
        self.policy_refresh_seconds = policy_refresh_seconds
        self.config = config
        self.http_client = http_client
        self.device_token_provider = device_token_provider
        self.heartbeat_interval_seconds = heartbeat_interval_seconds
        self.process_controller = process_controller
        self.dns_filter = dns_filter
        self._dns_cache_flusher = dns_cache_flusher
        self.notifier = notifier
        self.eye_break_reminder: Optional[EyeBreakReminder] = (
            eye_break_reminder if eye_break_reminder is not None else EyeBreakReminder()
        )
        self.expected_system_dns: Optional[str] = (expected_system_dns or "").strip() or None
        self.dns_interface_name: Optional[str] = (dns_interface_name or "").strip() or None
        self.dns_tamper_check_seconds: int = max(1, int(dns_tamper_check_seconds))
        self._dns_status_checker = dns_status_checker or check_adapter_dns_status
        self.last_dns_tamper_check: Optional[datetime] = None
        self._dns_tamper_active: bool = self.store.get_state("dns_tamper_state") == "tampered"

        self._state_lock = threading.RLock()
        self.command_state = CommandState()
        self._restore_persisted_pause()
        self.backend_online: bool = False
        self.dns_proxy_active: bool = False
        self._active_policy_checksum: Optional[str] = None
        self.policy: Optional[AgentPolicy] = self._load_cached_policy()
        self._apply_policy_to_dns_filter()
        self.app_group_tracker: AppGroupBudgetTracker = (
            app_group_tracker
            if app_group_tracker is not None
            else AppGroupBudgetTracker(store=self.store)
        )

        # Monotonic clock used to measure usage intervals independent of the
        # system wall clock (immune to clock rollback/forward tampering).
        self._clock = MonotonicClock()
        self._last_poll_mono: Optional[float] = None

        self.previous_sample: Optional[ActivitySample] = None
        self.previous_at: Optional[datetime] = None
        self._previous_sample_sha256: Optional[str] = None
        self._fraction_key = None
        self._fraction_seconds = 0.0
        self.last_policy_refresh: Optional[datetime] = None
        self.last_sync_attempt: Optional[datetime] = None
        self.last_heartbeat_at: Optional[datetime] = None
        self.pending_commands: List[Dict[str, Any]] = []
        self.last_enforcement_actions: List[EnforcementAction] = []
        self.access_status_check_seconds = access_status_check_seconds
        self.last_access_status_check: Optional[datetime] = None
        self._access_request_states: Dict[str, str] = {}
        self._dns_notify_dedup: Dict[str, float] = {}
        self._dns_notify_dedup_seconds: float = 15.0
        self._blocked_app_dedup: Dict[Tuple[Any, Any, str, str, bool], float] = {}
        self._blocked_app_dedup_seconds: float = 30.0

        # WebSocket urgent-command client (sub-second command delivery).
        self.ws_client: Optional[WebSocketAgentClient] = None
        self._ws_connect_task: Optional[asyncio.Task] = None

    @staticmethod
    def _coerce_cached_policy_for_verification(saved_policy: Dict[str, Any]) -> Dict[str, Any]:
        """Ensure legacy `AgentPolicy.to_dict()` caches map cleanly to canonical verification keys."""
        if "weekday_limit_min" in saved_policy or "schedule_matrix" in saved_policy:
            return saved_policy
        if "weekday_quota_minutes" not in saved_policy and "weekly_schedule" not in saved_policy:
            return saved_policy
        normalized = dict(saved_policy)
        normalized.setdefault("weekday_limit_min", saved_policy.get("weekday_quota_minutes"))
        normalized.setdefault("weekend_limit_min", saved_policy.get("weekend_quota_minutes"))
        raw_weekly = saved_policy.get("weekly_schedule")
        if isinstance(raw_weekly, list):
            normalized.setdefault(
                "schedule_matrix",
                [
                    [1 if cell is True else (0 if cell is False else cell) for cell in day]
                    if isinstance(day, list)
                    else day
                    for day in raw_weekly
                ],
            )
        return normalized

    def _log_cached_policy_tampered(self, error_msg: Optional[str], policy_version: Any = None) -> None:
        logger.error("cached_policy_tampered: %s", error_msg)
        self.store.log_event(
            "cached_policy_tampered",
            datetime.now(timezone.utc),
            details={
                "error": error_msg or "Cached policy integrity verification failed",
                "policy_version": policy_version,
            },
        )

    def _load_cached_policy(self) -> Optional[AgentPolicy]:
        try:
            record = self.store.load_policy_record()
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            if self.config is not None:
                self._log_cached_policy_tampered(f"Corrupted cached policy JSON: {error}")
            else:
                logger.warning("Failed to parse cached policy JSON: %s", error)
            return None

        if not record:
            return None

        saved_policy = record.get("policy")
        saved_version = record.get("policy_version")
        if not isinstance(saved_policy, dict) or not saved_policy:
            if self.config is not None:
                self._log_cached_policy_tampered("Invalid cached policy object", saved_version)
            return None

        integrity = record.get("integrity")
        if not isinstance(integrity, dict):
            integrity = {}

        if self.config is not None and integrity:
            verifiable_policy = self._coerce_cached_policy_for_verification(saved_policy)
            envelope = {
                "policy": verifiable_policy,
                "policy_version": (
                    saved_version
                    if saved_version is not None and int(saved_version) > 0
                    else integrity.get("policy_version")
                ),
                "checksum": integrity.get("checksum"),
                "signature": integrity.get("signature"),
                "signature_algorithm": integrity.get("signature_algorithm"),
                "key_id": integrity.get("key_id"),
            }
            verify_res = verify_and_parse_agent_policy(
                envelope,
                self.config,
                expected_child_id=self._resolve_expected_child_id(),
            )
            if not verify_res.success or verify_res.policy is None:
                self._log_cached_policy_tampered(verify_res.error, saved_version)
                return None

            self._active_policy_checksum = verify_res.integrity.get("checksum")
            return verify_res.policy

        # Fail-closed in production when Ed25519 key is configured (no local PolicySource)
        # and integrity metadata was stripped/missing from the SQLite cache on disk.
        if (
            self.config is not None
            and (self.config.env or ENV_PRODUCTION).strip().lower() == ENV_PRODUCTION
            and bool(self.config.ed25519_public_key_pem)
            and not (self.policy_source.policy_file or self.policy_source.api_url)
        ):
            self._log_cached_policy_tampered(
                "Cached policy missing integrity metadata in production",
                saved_version,
            )
            return None

        try:
            return parse_policy(saved_policy)
        except ValueError as error:
            if self.config is not None:
                self._log_cached_policy_tampered(str(error), saved_version)
            else:
                logger.warning("Cached policy failed validation: %s", error)
            return None

    def _current_policy_version(self) -> Optional[int]:
        persisted = self.store.load_policy_version()
        if self.policy is not None:
            if persisted is not None:
                return max(int(self.policy.version), int(persisted))
            return int(self.policy.version)
        return persisted

    def _current_policy_checksum(self) -> Optional[str]:
        if self.policy is None:
            return None
        return self._active_policy_checksum

    def _resolve_expected_child_id(self) -> Optional[str]:
        store_child = (self.store.child_id or "").strip() if self.store else ""
        config_child = (self.config.child_id or "").strip() if self.config else ""
        # Prefer explicit store/config child IDs; only fall back to disk pairing file
        # if neither is set, so unit tests never leak host pairing state.
        if store_child and (store_child != "child_001" or not config_child):
            return store_child
        if config_child:
            return config_child
        if store_child:
            return store_child
        disk_child = load_child_id()
        return disk_child.strip() if disk_child else None

    def _apply_policy_to_dns_filter(self, *, flush_cache: bool = False) -> None:
        if self.dns_filter is not None and self.policy is not None:
            self.dns_filter.update_from_policy(
                blocked_web_categories=self.policy.blocked_web_categories,
                safe_search_enabled=self.policy.safe_search_enabled,
                blocked_domains=self.policy.blocked_domains,
                allowed_domains=self.policy.allowed_domains,
            )
            if flush_cache:
                try:
                    if self._dns_cache_flusher is not None:
                        self._dns_cache_flusher()
                    else:
                        flush_dns_cache()
                except Exception as error:
                    logger.warning("DNS cache flush after policy update failed: %s", error)

    def record_dns_event(
        self,
        event_type: str,
        domain: str,
        details: Optional[Dict[str, Any]] = None,
        now: Optional[datetime] = None,
    ) -> None:
        """Record a domain-only DNS event from LocalDNSProxy into EventStore."""
        timestamp = now or datetime.now(timezone.utc)
        merged_details = dict(details or {})
        if self.policy is not None:
            merged_details.setdefault("policy_id", self.policy.policy_id)
        self.store.log_event(
            event_type,
            timestamp,
            subject=domain,
            details=merged_details,
        )
        if event_type == "blocked_domain" and self.notifier is not None:
            domain_key = (domain or "").strip().lower()
            mono_ts = monotonic_now()
            last_notified = self._dns_notify_dedup.get(domain_key)
            if last_notified is None or (mono_ts - last_notified) >= self._dns_notify_dedup_seconds:
                self._dns_notify_dedup[domain_key] = mono_ts
                cutoff = mono_ts - max(60.0, self._dns_notify_dedup_seconds * 4.0)
                for stale_k in [k for k, v in self._dns_notify_dedup.items() if v < cutoff]:
                    self._dns_notify_dedup.pop(stale_k, None)
                self.notifier.notify_domain_blocked(domain)

    def _restore_persisted_pause(self, now: Optional[datetime] = None) -> None:
        """Reload any non-expired `paused_until` from SQLite `agent_state` across restarts."""
        with self._state_lock:
            raw = self.store.get_state("paused_until")
            if not raw:
                return
            parsed = parse_iso_utc(raw)
            ref_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
            if parsed is not None and ref_now < parsed:
                self.command_state.paused_until = parsed
            else:
                self.command_state.paused_until = None
                self.store.delete_state("paused_until")

    def _persist_pause_state(
        self,
        paused_until: Optional[datetime],
        now: Optional[datetime] = None,
    ) -> None:
        """Persist or clear `paused_until` (UTC ISO) in SQLite `agent_state`."""
        ref_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        with self._state_lock:
            if paused_until is not None:
                paused_utc = (
                    paused_until.astimezone(timezone.utc)
                    if paused_until.tzinfo is not None
                    else paused_until.replace(tzinfo=timezone.utc)
                )
                if ref_now < paused_utc:
                    self.command_state.paused_until = paused_utc
                    self.store.set_state("paused_until", paused_utc.isoformat(), ref_now)
                    return
            self.command_state.paused_until = None
            self.store.delete_state("paused_until")

    def _check_pause_expiry(self, now: datetime) -> bool:
        """Auto-expire persisted `paused_until` cleanly (including offline)."""
        with self._state_lock:
            if self.command_state.expire_pause_if_needed(now):
                self.store.delete_state("paused_until")
                return True
            return False

    def _execute_wipe_cache(self, cmd_id: str, now: datetime) -> int:
        """Idempotently wipe ONLY cached local events in SQLite and clear in-memory buffers."""
        clean_id = (cmd_id or "").strip()
        last_wipe_id = self.store.get_state("last_wipe_command_id")
        if clean_id and last_wipe_id == clean_id:
            logger.info("Duplicate wipe_cache command skipped (idempotent): cleared 0 cached events")
            return 0

        deleted_count = self.store.wipe_cached_events()
        self._dns_notify_dedup.clear()
        self._blocked_app_dedup.clear()
        self._fraction_key = None
        self._fraction_seconds = 0.0
        if clean_id:
            self.store.set_state("last_wipe_command_id", clean_id, now)
        logger.info("Executed wipe_cache command: cleared %d cached events", deleted_count)
        return deleted_count

    def check_dns_tamper(
        self,
        now: datetime,
        *,
        force: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Periodically verify system DNS still points to expected local proxy (read-only)."""
        if not self.dns_proxy_active or not self.expected_system_dns or not self.dns_interface_name:
            return None
        if (
            not force
            and self.last_dns_tamper_check is not None
            and (now - self.last_dns_tamper_check).total_seconds()
            < self.dns_tamper_check_seconds
        ):
            return None

        self.last_dns_tamper_check = now
        status = self._dns_status_checker(self.dns_interface_name, self.expected_system_dns)
        if not isinstance(status, dict) or not status.get("check_ok", False):
            return status if isinstance(status, dict) else None

        if status.get("tampered", False):
            if not self._dns_tamper_active:
                self._dns_tamper_active = True
                self.store.set_state("dns_tamper_state", "tampered", now)
                details: Dict[str, Any] = {
                    "interface_name": self.dns_interface_name,
                    "expected_dns": self.expected_system_dns,
                    "configured_dns": list(status.get("configured_dns") or []),
                    "is_dhcp": bool(status.get("is_dhcp", False)),
                }
                if self.policy is not None:
                    details["policy_id"] = self.policy.policy_id
                self.store.log_event(
                    "dns_tamper",
                    now,
                    subject="dns_manual_change",
                    details=details,
                )
                if self.notifier is not None:
                    self.notifier.notify(
                        "OpenGuard Kids — Thay đổi cài đặt DNS",
                        "Cài đặt DNS của máy đã được thay đổi khỏi bộ lọc OpenGuard Kids và đã được ghi nhận tới Bố/Mẹ.",
                    )
        else:
            if self._dns_tamper_active:
                self._dns_tamper_active = False
                self.store.set_state("dns_tamper_state", "ok", now)

        return status

    def get_status_snapshot(self, now: Optional[datetime] = None) -> TrayStatusSnapshot:
        """Build a live status snapshot for Tray UI and CLI status views."""
        now = now or datetime.now(timezone.utc)
        paired = bool(self.device_token_provider and self.device_token_provider())
        with self._state_lock:
            self._check_pause_expiry(now)
            policy = self.policy
            previous_sample = self.previous_sample
            online = self.backend_online
            dns_proxy_active = self.dns_proxy_active
            is_locked = self.command_state.is_locked
            lock_message = self.command_state.lock_message
            paused_until = (
                self.command_state.paused_until
                if self.command_state.is_paused(now)
                else None
            )
            state = previous_sample.state if previous_sample else "active"
            if policy is not None:
                local_date = policy.local_date(now)
                used_min = self.store.daily_usage_seconds(local_date) // 60
                base_quota = policy.quota_for(now.astimezone(ZoneInfo(policy.timezone)))
                quota_min = base_quota + self.command_state.effective_bonus_minutes(local_date)
                remaining_min = max(0, quota_min - used_min)
                policy_name = policy.name or policy.policy_id
            else:
                local_date = now.astimezone().date()
                used_min = self.store.daily_usage_seconds(local_date) // 60
                quota_min = 0
                remaining_min = 0
                policy_name = ""

        return TrayStatusSnapshot(
            paired=paired,
            online=online,
            state=state,
            used_minutes=used_min,
            quota_minutes=quota_min,
            remaining_minutes=remaining_min,
            is_locked=is_locked,
            lock_message=lock_message,
            paused_until=paused_until,
            policy_name=policy_name,
            dns_proxy_active=dns_proxy_active,
        )

    def refresh_policy(self, now: datetime, force: bool = False) -> None:
        if (
            not force
            and self.last_policy_refresh is not None
            and (now - self.last_policy_refresh).total_seconds()
            < self.policy_refresh_seconds
        ):
            return

        self.last_policy_refresh = now
        try:
            updated_policy = self.policy_source.fetch()
        except (requests.exceptions.RequestException, OSError, ValueError) as error:
            error_message = str(error)
            used_local_fallback = False
            if self.policy is None:
                try:
                    updated_policy = self.policy_source.fetch_local()
                except (OSError, ValueError) as local_error:
                    error_message += f"; policy file fallback failed: {local_error}"
                else:
                    if updated_policy is not None:
                        self.policy = updated_policy
                        self._apply_policy_to_dns_filter()
                        self.store.save_policy(
                            updated_policy.to_dict(),
                            now,
                            policy_version=updated_policy.version,
                        )
                        used_local_fallback = True
            self.store.log_event(
                "policy_fetch_failed",
                now,
                details={"error": error_message},
                dedupe_key=f"policy_fetch_failed:{now.date().isoformat()}",
            )
            if self.policy is None:
                print(
                    "[CẢNH BÁO] Không tải được policy; Agent vẫn ghi nhận "
                    "hoạt động nhưng chưa thể áp quota/lịch."
                )
            elif used_local_fallback:
                print(
                    "[CẢNH BÁO] Backend không khả dụng; "
                    f"áp dụng policy cục bộ {self.policy.policy_id}."
                )
            else:
                print(f"[CẢNH BÁO] Không tải được policy; giữ policy đã lưu: {error}")
            return

        if updated_policy is not None:
            self.policy = updated_policy
            self._apply_policy_to_dns_filter(flush_cache=True)
            self.store.save_policy(
                updated_policy.to_dict(),
                now,
                policy_version=updated_policy.version,
            )
            print(f"[*] Đã áp dụng policy {updated_policy.policy_id}.")
        elif self.policy is None:
            self.store.log_event(
                "policy_unavailable",
                now,
                details={"message": "Chưa có policy từ Backend hoặc file cấu hình."},
                dedupe_key="policy_unavailable",
            )
            print(
                "[CẢNH BÁO] Chưa có policy. Agent vẫn ghi nhận hoạt động "
                "cục bộ nhưng chưa thể áp quota/lịch."
            )

    def set_app_groups(
        self,
        groups: Iterable[Union[AppGroupRule, Dict[str, Any]]],
        *,
        persist: bool = True,
    ) -> Tuple[AppGroupRule, ...]:
        """Update active custom app-group rules for per-group budget tracking."""
        return self.app_group_tracker.set_rules(groups, persist=persist)

    def _local_date(self, dt: datetime) -> date:
        if self.policy is not None:
            return self.policy.local_date(dt)
        return dt.astimezone().date()

    def _resolve_sample_sha256(self, sample: ActivitySample) -> Optional[str]:
        """Best-effort SHA-256 resolution for the active foreground sample."""
        direct_sha = getattr(sample, "executable_sha256", None) or getattr(sample, "sha256", None)
        if direct_sha:
            return str(direct_sha).strip().lower()
        if self.process_controller is None or not sample.app_name:
            return None
        sample_exe = getattr(sample, "exe", None)
        if sample_exe:
            return self.process_controller._hash_provider(sample_exe)
        if self.app_group_tracker.has_sha256_rules:
            return self.process_controller.resolve_executable_sha256(sample.app_name)
        return None

    def poll_once(self, now: Optional[datetime] = None) -> ActivitySample:
        now = now or datetime.now(timezone.utc)
        if now.tzinfo is None:
            raise ValueError("Thời gian poll phải có múi giờ.")

        self.last_enforcement_actions = []
        self._check_pause_expiry(now)

        # Detect system clock tampering (rollback/forward) against the
        # server-anchored monotonic estimate before using wall-clock `now`.
        anomaly = self._clock.detect_anomaly(now)
        if anomaly is not None:
            self.store.log_event(
                "system_clock_anomaly",
                now,
                details={"anomaly": anomaly},
                dedupe_key=f"system_clock_anomaly:{now.date().isoformat()}",
            )
            print(f"[CẢNH BÁO] Phát hiện bất thường đồng hồ hệ thống: {anomaly}")

        self.refresh_policy(now)
        self.check_dns_tamper(now)
        sample = self.activity_source.sample()
        if not isinstance(sample, ActivitySample):
            raise TypeError("activity_source.sample() phải trả ActivitySample.")

        previous = self.previous_sample
        previous_at = self.previous_at
        if previous is None or previous.state != sample.state:
            self.store.log_event(
                "device_state",
                now,
                subject=sample.state,
                details={
                    "previous_state": previous.state if previous else None,
                    "idle_seconds": sample.idle_seconds,
                },
            )

        # Measure elapsed interval with the monotonic clock (immune to system
        # clock changes) rather than wall-clock `now - previous_at`.
        mono_now = monotonic_now()
        elapsed_seconds: Optional[float] = None
        if previous is not None and previous_at is not None and self._last_poll_mono is not None:
            elapsed_seconds = self._clock.elapsed_since(self._last_poll_mono)
        self._last_poll_mono = mono_now

        if previous is not None and previous_at is not None and elapsed_seconds is not None:
            self._record_elapsed_usage(
                previous,
                previous_at,
                now,
                elapsed_seconds=elapsed_seconds,
                executable_sha256=self._previous_sample_sha256,
            )

        if self.eye_break_reminder is not None:
            if (
                sample.state in ("idle", "locked")
                or sample.idle_seconds >= self.eye_break_reminder.idle_reset_seconds
            ):
                self.eye_break_reminder.record_activity(
                    sample.state,
                    0.0,
                    idle_seconds=sample.idle_seconds,
                )
            elif previous is not None and previous_at is not None and previous.state == "active":
                eye_elapsed = (
                    (now - previous_at).total_seconds()
                    if (elapsed_seconds is None or elapsed_seconds < 1.0)
                    else elapsed_seconds
                )
                if 0 < eye_elapsed <= self.poll_seconds * 2:
                    eye_event = self.eye_break_reminder.record_activity(
                        "active",
                        eye_elapsed,
                        idle_seconds=sample.idle_seconds,
                    )
                    if eye_event is not None and self.notifier is not None:
                        self.notifier.notify_eye_break(
                            eye_event.interval_minutes,
                            eye_event.break_seconds,
                        )

        sample_sha256 = (
            self._resolve_sample_sha256(sample)
            if sample.state == "active" and sample.app_name
            else None
        )

        if self.policy:
            self._evaluate_policy(sample, now)

        self._evaluate_app_groups(sample, now, executable_sha256=sample_sha256)

        self.previous_sample = sample
        self.previous_at = now
        self._previous_sample_sha256 = sample_sha256
        self._sync_pending_events(now)
        return sample

    def _current_token(self) -> Optional[str]:
        return self.device_token_provider() if self.device_token_provider else None

    async def sync_with_backend(
        self,
        now: Optional[datetime] = None,
        *,
        force: bool = False,
    ) -> Optional[HeartbeatResult]:
        """Send POST /api/heartbeat, apply/ack commands, sync policy, and upload events."""
        if not self.config or not self.http_client or not self.device_token_provider:
            return None

        now = now or datetime.now(timezone.utc)
        if (
            not force
            and self.last_heartbeat_at is not None
            and (now - self.last_heartbeat_at).total_seconds()
            < self.heartbeat_interval_seconds
        ):
            return None

        device_token = self._current_token()
        if not device_token:
            logger.debug("Skipping backend sync: agent is not paired (no device token)")
            return None

        self.last_heartbeat_at = now
        self._check_pause_expiry(now)
        local_date = (
            self.policy.local_date(now) if self.policy else now.astimezone().date()
        )
        used_today_min = self.store.daily_usage_seconds(local_date) // 60
        current_version = self.policy.version if self.policy else 0
        workstation_locked = (
            self.previous_sample.state == "locked"
            if self.previous_sample is not None
            else False
        )
        is_locked = self.command_state.is_locked or workstation_locked

        hb_result = await send_heartbeat(
            self.http_client,
            device_token,
            policy_version=current_version,
            used_today_min=used_today_min,
            is_locked=is_locked,
            lock_message=self.command_state.lock_message,
            paused_until=(
                self.command_state.paused_until
                if self.command_state.is_paused(now)
                else None
            ),
            agent_version=self.config.agent_version,
        )

        if not hb_result.success:
            self.backend_online = False
            self.store.log_event(
                "heartbeat_failed",
                now,
                details={
                    "error": hb_result.error,
                    "status_code": hb_result.status_code,
                },
                dedupe_key=f"heartbeat_failed:{now.date().isoformat()}",
            )
            return hb_result

        self.backend_online = True

        latest_token = self._current_token() or device_token
        if latest_token and (
            latest_token != device_token
            or (
                self.ws_client is not None
                and latest_token != self.ws_client.device_token
            )
        ):
            self._schedule_ws_ensure(latest_token)

        # Anchor monotonic clock to server time so usage intervals measured
        # with time.monotonic() can be expressed as wall-clock estimates and
        # clock tampering can be detected.
        if hb_result.server_time:
            self._clock.anchor_server_time(hb_result.server_time)

        if hb_result.paused_until:
            parsed_pause = parse_iso_utc(hb_result.paused_until)
            if parsed_pause is not None:
                self._persist_pause_state(parsed_pause, now)

        if hb_result.pending_data_wipe_at:
            deleted_events = self.store.clear_all_events()
            logger.info(
                "Parent data-wipe request completed: cleared %d cached events",
                deleted_events,
            )
            try:
                completed_at = datetime.fromisoformat(
                    hb_result.pending_data_wipe_at.replace("Z", "+00:00")
                )
                if completed_at.tzinfo is None:
                    completed_at = completed_at.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                logger.error("Invalid pending data-wipe timestamp; clearing request")
                completed_at = now
            wipe_token = self._current_token() or device_token
            hb_result = await send_heartbeat(
                self.http_client,
                wipe_token,
                policy_version=current_version,
                used_today_min=0,
                is_locked=is_locked,
                lock_message=self.command_state.lock_message,
                paused_until=(
                    self.command_state.paused_until
                    if self.command_state.is_paused(now)
                    else None
                ),
                agent_version=self.config.agent_version,
                data_wipe_completed_at=completed_at,
            )
            if hb_result.success:
                if hb_result.server_time:
                    self._clock.anchor_server_time(hb_result.server_time)
                self.backend_online = True

        status_token = self._current_token() or device_token
        await self._sync_access_request_statuses(now, status_token)

        if hb_result.commands:
            cmd_token = self._current_token() or device_token
            await self._process_backend_commands(hb_result.commands, now, local_date, cmd_token)

        needs_policy = (
            hb_result.policy_updated
            or self.policy is None
            or (hb_result.policy_version > 0 and hb_result.policy_version != current_version)
        )
        if needs_policy:
            await self.sync_policy_from_backend(now, device_token=self._current_token())

        groups_token = self._current_token() or device_token
        fetched_groups = await fetch_app_groups(self.http_client, groups_token)
        if fetched_groups is not None:
            try:
                self.set_app_groups(fetched_groups, persist=True)
            except (TypeError, ValueError) as error:
                logger.warning("Failed to apply fetched app groups: %s", error)

        await self.upload_events_to_backend(now, device_token=self._current_token())
        return hb_result

    async def _process_backend_commands(
        self,
        commands: List[Dict[str, Any]],
        now: datetime,
        local_date: Any,
        device_token: str,
    ) -> None:
        """Apply incoming remote commands and acknowledge them on POST /commands/{id}/ack."""
        assert self.http_client is not None
        policy_id = self.policy.policy_id if self.policy else None

        for cmd in commands:
            self.pending_commands.append(cmd)
            applied_type = self.command_state.apply_command(cmd, now, local_date=local_date)
            cmd_id = str(cmd.get("id") or "").strip()

            if applied_type == "wipe_cache":
                self._execute_wipe_cache(cmd_id, now)
            elif applied_type == "lock":
                self._persist_pause_state(None, now)
                self.store.log_event(
                    "locked",
                    now,
                    subject="remote_lock",
                    details={"policy_id": policy_id, "command_id": cmd_id},
                )
                if self.notifier is not None:
                    self.notifier.notify_device_locked(self.command_state.lock_message)
            elif applied_type in ("bonus_15m", "pause_2h", "unlock"):
                if applied_type == "pause_2h":
                    self._persist_pause_state(self.command_state.paused_until, now)
                elif applied_type == "unlock":
                    self._persist_pause_state(None, now)
                self.store.log_event(
                    "override_granted",
                    now,
                    subject=applied_type,
                    details={"policy_id": policy_id, "command_id": cmd_id},
                )
                if applied_type == "bonus_15m" and self.notifier is not None:
                    self.notifier.notify(
                        "OpenGuard Kids — Thưởng thêm thời gian",
                        "Bố/Mẹ vừa tặng thêm 15 phút sử dụng máy hôm nay!",
                    )
            else:
                self.store.log_event(
                    "remote_command_received",
                    now,
                    subject=str(cmd.get("command_type") or cmd.get("command") or "unknown"),
                    details={"command": cmd},
                )

            if cmd_id:
                ack_token = self._current_token() or device_token
                await acknowledge_command(self.http_client, ack_token, cmd_id)

    async def upload_events_to_backend(
        self,
        now: Optional[datetime] = None,
        *,
        device_token: Optional[str] = None,
    ) -> int:
        """Upload queued local events to TV2's POST /events endpoint."""
        if not self.http_client:
            return 0
        token = device_token or (
            self.device_token_provider() if self.device_token_provider else None
        )
        if not token:
            return 0

        pending = self.store.pending_events(limit=100)
        if not pending:
            return 0

        now = now or datetime.now(timezone.utc)
        policy_id = self.policy.policy_id if self.policy else None
        upload_res = await upload_pending_events(
            self.http_client,
            token,
            pending,
            default_policy_id=policy_id,
        )
        mark_ids = upload_res.synced_ids + upload_res.skipped_local_ids
        if mark_ids:
            self.store.mark_events_synced(mark_ids, now)
        return len(upload_res.synced_ids)

    async def sync_policy_from_backend(
        self,
        now: Optional[datetime] = None,
        *,
        device_token: Optional[str] = None,
    ) -> Optional[PolicySyncResult]:
        """Fetch active policy from GET /api/agent/policy, verify integrity, and cache."""
        if not self.config or not self.http_client:
            return None

        token = device_token or (
            self.device_token_provider() if self.device_token_provider else None
        )
        if not token:
            return None

        now = now or datetime.now(timezone.utc)
        result = await fetch_active_policy(
            self.http_client,
            self.config,
            token,
            current_policy_version=self._current_policy_version(),
            current_policy_checksum=self._current_policy_checksum(),
            expected_child_id=self._resolve_expected_child_id(),
        )
        if not result.success or result.policy is None:
            self.store.log_event(
                "policy_sync_failed",
                now,
                details={
                    "error": result.error,
                    "status_code": result.status_code,
                },
                dedupe_key=f"policy_sync_failed:{now.date().isoformat()}",
            )
            return result

        self.policy = result.policy
        self._active_policy_checksum = result.integrity.get("checksum")
        self._apply_policy_to_dns_filter(flush_cache=True)
        cached_payload = (
            dict(result.raw_policy)
            if isinstance(result.raw_policy, dict)
            else result.policy.to_dict()
        )
        cached_payload.setdefault("policy_id", result.policy.policy_id)
        cached_payload.setdefault("timezone", result.policy.timezone)
        self.store.save_policy(
            cached_payload,
            now,
            policy_version=result.policy_version,
            integrity=result.integrity,
        )
        self.store.log_event(
            "policy_synced",
            now,
            subject=result.policy.policy_id,
            details={
                "policy_version": result.policy_version,
                "signature_verified": result.signature_verified,
            },
            dedupe_key=f"policy_synced:{result.policy.policy_id}:v{result.policy_version}",
        )
        logger.info(
            "Applied backend policy %s (v%d, verified=%s)",
            result.policy.policy_id,
            result.policy_version,
            result.signature_verified,
        )
        return result

    async def _sync_access_request_statuses(
        self,
        now: datetime,
        device_token: str,
    ) -> None:
        """Poll the authenticated device's own access-request statuses.

        Runs inside the existing backend-sync cycle (so it is throttled by the
        heartbeat interval, not continuous). Notifies the tray only on a
        pending -> approved/rejected transition or on first sighting of an
        already-resolved request, and never re-notifies the same resolution.
        Pending requests produce no notification. Failures are logged and
        skipped without altering known states (no stale results shown as new).
        """
        if not self.http_client:
            return
        if (
            self.last_access_status_check is not None
            and (now - self.last_access_status_check).total_seconds()
            < self.access_status_check_seconds
        ):
            return
        self.last_access_status_check = now

        ok, requests_list, error = await fetch_device_access_requests(
            self.http_client,
            device_token,
        )
        if not ok:
            self.store.log_event(
                "access_status_sync_failed",
                now,
                details={"error": error or "unknown"},
                dedupe_key=f"access_status_sync_failed:{now.date().isoformat()}",
            )
            return

        for item in requests_list or []:
            request_id = str(item.get("id") or "").strip()
            if not request_id:
                continue
            new_status = str(item.get("status") or "").strip().lower()
            if new_status not in ("pending", "approved", "rejected"):
                continue
            previous = self._access_request_states.get(request_id)
            self._access_request_states[request_id] = new_status
            if new_status == "pending":
                # Never notify for pending; avoids repeated pending messages.
                continue
            if previous == new_status:
                # Already surfaced this exact resolution on a previous poll.
                continue
            request_type = str(item.get("request_type") or "")
            type_label = "thêm 15 phút" if request_type == "extra_time" else "báo chặn nhầm"
            reply = str(item.get("parent_reply") or "").strip()
            if self.notifier is not None:
                self.notifier.notify_access_request_resolved(type_label, new_status, reply)

    # ------------------------------------------------------------------
    # WebSocket urgent-command integration
    # ------------------------------------------------------------------

    @property
    def ws_url(self) -> str:
        """Resolve the WebSocket URL from the backend base URL."""
        raw_base = (
            (self.config.backend_base_url if self.config and self.config.backend_base_url else "")
            or self.backend_url
            or "http://localhost:8000"
        )
        base = raw_base.strip().rstrip("/")
        if base.startswith("http://"):
            return "ws://" + base[len("http://"):]
        if base.startswith("https://"):
            return "wss://" + base[len("https://"):]
        if not (base.startswith("ws://") or base.startswith("wss://")):
            return "ws://" + base
        return base

    @property
    def urgent_command_latency_records(self) -> list:
        """List of ACK latency records (for integration testing / SLA verification)."""
        if self.ws_client is None:
            return []
        return self.ws_client.latency_records

    async def _refresh_ws_auth(self) -> Optional[str]:
        """Attempt to obtain a fresh device token after a WebSocket auth rejection."""
        failed_token = self.ws_client.device_token if self.ws_client is not None else None
        latest = self._current_token()
        if latest and latest != failed_token:
            return latest
        if self.http_client is not None and self.http_client.refresh_callback is not None:
            try:
                refreshed = await self.http_client._invoke_refresh_callback(failed_token or "")
            except Exception as exc:  # noqa: BLE001
                logger.warning("WebSocket HTTP token refresh failed: %s", exc)
                refreshed = None
            if refreshed and refreshed != failed_token:
                return refreshed
        latest = self._current_token()
        if latest and latest != failed_token:
            return latest
        return None

    def _schedule_ws_ensure(self, device_token: str) -> None:
        """Best-effort, non-blocking trigger to reconnect WebSocket after token refresh."""
        if not device_token:
            return
        try:
            task = asyncio.create_task(
                self._ensure_ws_client(device_token),
                name="ws-ensure-after-refresh",
            )
            self._ws_connect_task = task
            task.add_done_callback(
                lambda t: logger.debug("Background WS reconnect error: %s", t.exception())
                if not t.cancelled() and t.exception() is not None
                else None
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("Skipping background WS reconnect: %s", exc)

    async def _ensure_ws_client(self, device_token: str) -> None:
        """Lazily create and connect (or recover after token refresh) the WebSocket urgent-command client."""
        if not device_token:
            return
        if self.ws_client is not None and self.ws_client.is_connected:
            return
        if self.ws_client is None:
            self.ws_client = WebSocketAgentClient(
                ws_url=self.ws_url,
                device_token=device_token,
                on_command=self._handle_urgent_command,
                tls_pins_sha256=(self.config.tls_pins_sha256 if self.config else None),
                env=(self.config.env if self.config else ENV_PRODUCTION),
                token_provider=self.device_token_provider,
                on_auth_refresh=self._refresh_ws_auth,
            )
            await self.ws_client.connect()
            return

        if self.ws_client._auth_failed:
            if device_token != self.ws_client.device_token:
                logger.info("Reconnecting WebSocket client with refreshed device token")
                await self.ws_client.disconnect()
                self.ws_client.device_token = device_token
                self.ws_client._auth_failed = False
                await self.ws_client.connect()
            return

        if not self.ws_client.is_connected:
            await self.ws_client.connect()

    async def _stop_ws_client(self) -> None:
        """Disconnect the WebSocket urgent-command client."""
        connect_task = self._ws_connect_task
        self._ws_connect_task = None
        if connect_task is not None and not connect_task.done():
            connect_task.cancel()
            try:
                await connect_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        if self.ws_client is not None:
            await self.ws_client.disconnect()
            self.ws_client = None

    async def _handle_urgent_command(self, cmd: UrgentCommand) -> None:
        """Apply an urgent command pushed over WebSocket and send ACK.

        ACK latency is measured by WebSocketAgentClient.send_ack().
        The command is applied through the same CommandState as heartbeat-delivered
        commands so behaviour is identical regardless of transport.
        """
        token = self.device_token_provider() if self.device_token_provider else None
        if not token:
            logger.warning("Cannot apply urgent command %s: no device token", cmd.command_id)
            return

        policy_id = self.policy.policy_id if self.policy else None
        now = datetime.now(timezone.utc)
        local_date = self.policy.local_date(now) if self.policy else now.astimezone().date()

        cmd_dict = {
            "id": cmd.command_id,
            "command_type": cmd.command_type,
            "parameters": cmd.parameters,
        }
        self.pending_commands.append(cmd_dict)
        applied_type = self.command_state.apply_command(cmd_dict, now, local_date=local_date)

        if applied_type == "wipe_cache":
            self._execute_wipe_cache(cmd.command_id, now)
        elif applied_type == "lock":
            self._persist_pause_state(None, now)
            self.store.log_event(
                "locked",
                now,
                subject="remote_lock",
                details={"policy_id": policy_id, "command_id": cmd.command_id, "transport": "websocket"},
            )
            if self.notifier is not None:
                self.notifier.notify_device_locked(self.command_state.lock_message)
        elif applied_type in ("bonus_15m", "pause_2h", "unlock"):
            if applied_type == "pause_2h":
                self._persist_pause_state(self.command_state.paused_until, now)
            elif applied_type == "unlock":
                self._persist_pause_state(None, now)
            self.store.log_event(
                "override_granted",
                now,
                subject=applied_type,
                details={"policy_id": policy_id, "command_id": cmd.command_id, "transport": "websocket"},
            )
            if applied_type == "bonus_15m" and self.notifier is not None:
                self.notifier.notify(
                    "OpenGuard Kids — Thưởng thêm thời gian",
                    "Bố/Mẹ vừa tặng thêm 15 phút sử dụng máy hôm nay!",
                )
        else:
            self.store.log_event(
                "remote_command_received",
                now,
                subject=str(cmd.command_type or "unknown"),
                details={"command": cmd_dict, "transport": "websocket"},
            )

        # Send ACK over WebSocket (records latency).
        if self.ws_client is not None:
            await self.ws_client.send_ack(cmd.command_id)

    async def run_cycle(
        self,
        now: Optional[datetime] = None,
        *,
        force_sync: bool = False,
    ) -> ActivitySample:
        """Run one complete runtime cycle: backend sync (if paired) + local poll + enforcement."""
        now = now or datetime.now(timezone.utc)
        await self.sync_with_backend(now, force=force_sync)
        return self.poll_once(now)

    def _record_elapsed_usage(
        self,
        previous: ActivitySample,
        previous_at: datetime,
        now: datetime,
        *,
        elapsed_seconds: Optional[float] = None,
        executable_sha256: Optional[str] = None,
    ) -> None:
        if previous.state != "active" or not previous.app_name:
            return

        # Use monotonic-measured elapsed time when real time passed between polls
        # (immune to system clock tampering). Fall back to wall-clock delta when
        # no meaningful real time elapsed (e.g. simulated/test polls passing `now`
        # directly, or sub-second poll intervals). Real production polls are spaced
        # by poll_seconds (>= 1s), so monotonic elapsed will normally exceed this.
        if elapsed_seconds is None or elapsed_seconds < 1.0:
            elapsed = (now - previous_at).total_seconds()
        else:
            elapsed = elapsed_seconds
        if elapsed <= 0 or elapsed > self.poll_seconds * 2:
            self._fraction_key = None
            self._fraction_seconds = 0.0
            return

        local_date = self._local_date(previous_at)
        fraction_key = (local_date, previous.app_name)
        if fraction_key != self._fraction_key:
            self._fraction_key = fraction_key
            self._fraction_seconds = 0.0
        self._fraction_seconds += elapsed
        whole_seconds = int(self._fraction_seconds)
        self._fraction_seconds -= whole_seconds
        self.store.record_usage(
            local_date,
            previous.app_name,
            whole_seconds,
            now,
        )
        if not self.command_state.is_locked and not self.command_state.is_paused(now):
            self.app_group_tracker.record_active_seconds(
                previous.app_name,
                elapsed,
                executable_sha256=executable_sha256,
                today=local_date,
            )

    def _log_blocked_app_event(
        self,
        *,
        now: datetime,
        policy_id: Any,
        pid: Any,
        process_name: str,
        reason: str,
        terminated: bool,
        details: Dict[str, Any],
    ) -> bool:
        """Log `blocked_app` while deduplicating identical tuples within 30s (monotonic)."""
        dedup_key = (
            policy_id,
            pid,
            (process_name or "").strip().casefold(),
            reason,
            bool(terminated),
        )
        mono_ts = monotonic_now()
        last_emitted = self._blocked_app_dedup.get(dedup_key)
        if (
            last_emitted is not None
            and (mono_ts - last_emitted) < self._blocked_app_dedup_seconds
        ):
            return False

        self._blocked_app_dedup[dedup_key] = mono_ts
        cutoff = mono_ts - max(120.0, self._blocked_app_dedup_seconds * 4.0)
        for stale_k in [k for k, v in self._blocked_app_dedup.items() if v < cutoff]:
            self._blocked_app_dedup.pop(stale_k, None)

        return self.store.log_event(
            "blocked_app",
            now,
            subject=process_name,
            details=details,
        )

    def _evaluate_policy(self, sample: ActivitySample, now: datetime) -> None:
        assert self.policy is not None
        local_date = self.policy.local_date(now)
        usage_seconds = self.store.daily_usage_seconds(local_date)
        base_quota_min = self.policy.quota_for(now.astimezone(ZoneInfo(self.policy.timezone)))
        bonus_min = self.command_state.effective_bonus_minutes(local_date)
        quota_seconds = (base_quota_min + bonus_min) * 60
        remaining_seconds = quota_seconds - usage_seconds
        policy_id = self.policy.policy_id
        paused = self.command_state.is_paused(now)
        schedule_closed = not self.policy.is_allowed_at(now)
        quota_exceeded_grace_elapsed = False

        if sample.state == "active" and schedule_closed and not paused:
            slot = now.astimezone(ZoneInfo(self.policy.timezone))
            slot_index = slot.hour * 2 + slot.minute // 30
            self.store.log_event(
                "schedule_closed",
                now,
                subject=sample.app_name,
                details={
                    "policy_id": policy_id,
                    "weekday": slot.weekday(),
                    "slot": slot_index,
                },
                dedupe_key=(
                    f"schedule_closed:{policy_id}:{local_date.isoformat()}:"
                    f"{slot.weekday()}:{slot_index}"
                ),
            )

        if quota_seconds > 0 and not paused:
            for warning_minutes in WARNINGS_MINUTES:
                warning_seconds = warning_minutes * 60
                if (
                    warning_seconds <= quota_seconds
                    and 0 < remaining_seconds <= warning_seconds
                ):
                    emitted = self.store.log_event(
                        "usage_warning",
                        now,
                        details={
                            "policy_id": policy_id,
                            "remaining_minutes": warning_minutes,
                        },
                        dedupe_key=(
                            f"usage_warning:{policy_id}:{local_date}:"
                            f"{warning_minutes}"
                        ),
                    )
                    if emitted:
                        print(
                            f"[CẢNH BÁO] Còn khoảng {warning_minutes} phút "
                            "thời gian sử dụng hôm nay."
                        )
                        if self.notifier is not None:
                            self.notifier.notify_warning(warning_minutes)

        if usage_seconds >= quota_seconds and not paused:
            self.store.log_event(
                "quota_reached",
                now,
                details={"policy_id": policy_id, "quota_seconds": quota_seconds},
                dedupe_key=f"quota_reached:{policy_id}:{local_date}",
            )
            grace_elapsed = usage_seconds - quota_seconds
            grace_started = self.store.log_event(
                "grace_period_started",
                now,
                details={
                    "policy_id": policy_id,
                    "grace_period_seconds": GRACE_PERIOD_SECONDS,
                },
                dedupe_key=f"grace_started:{policy_id}:{local_date}",
            )
            if grace_started:
                print("[CẢNH BÁO] Đã sử dụng hết quota ngày.")
                if self.notifier is not None:
                    self.notifier.notify_quota_reached()
            if grace_elapsed >= GRACE_PERIOD_SECONDS:
                quota_exceeded_grace_elapsed = True
                enforced = self.store.log_event(
                    "grace_period_elapsed",
                    now,
                    details={
                        "policy_id": policy_id,
                        "grace_period_seconds": GRACE_PERIOD_SECONDS,
                        "over_quota_seconds": grace_elapsed,
                    },
                    dedupe_key=f"grace_elapsed:{policy_id}:{local_date}",
                )
                if enforced:
                    print(
                        "[CẢNH BÁO] Đã hết thời gian ân hạn. "
                        "Agent ghi nhận trạng thái vượt giới hạn."
                    )

        if self.process_controller is not None:
            usage_by_app = self.store.daily_usage_by_app(local_date)
            target_names = {sample.app_name} if sample.app_name else set()
            actions = self.process_controller.enforce(
                self.policy,
                usage_by_app_seconds=usage_by_app,
                device_locked=self.command_state.is_locked,
                schedule_closed=schedule_closed,
                quota_exceeded=quota_exceeded_grace_elapsed,
                paused=paused,
                target_process_names=target_names,
            )
            self.last_enforcement_actions.extend(actions)
            for action in actions:
                details: Dict[str, Any] = {
                    "policy_id": action.policy_id,
                    "pid": action.pid,
                    "reason": action.reason,
                    "terminated": action.terminated,
                    "mode": action.mode,
                }
                if action.error:
                    details["error"] = action.error
                emitted = self._log_blocked_app_event(
                    now=now,
                    policy_id=action.policy_id,
                    pid=action.pid,
                    process_name=action.process_name,
                    reason=action.reason,
                    terminated=action.terminated,
                    details=details,
                )
                if emitted and self.notifier is not None:
                    self.notifier.notify_app_blocked(action.process_name, action.reason)

    def _evaluate_app_groups(
        self,
        sample: ActivitySample,
        now: datetime,
        *,
        executable_sha256: Optional[str] = None,
    ) -> None:
        if sample.state != "active" or not sample.app_name:
            return
        if self.command_state.is_locked or self.command_state.is_paused(now):
            return

        local_date = self._local_date(now)
        exceeded_group = self.app_group_tracker.is_app_group_exceeded(
            sample.app_name,
            executable_sha256=executable_sha256,
            today=local_date,
        )
        if exceeded_group is None or exceeded_group.daily_limit_min is None:
            return

        protected_names = (
            self.process_controller.protected_processes
            if self.process_controller is not None
            else PROTECTED_PROCESSES
        )
        sample_is_protected = sample.app_name.casefold() in protected_names
        reason_text = f"Hết ngân sách nhóm {exceeded_group.name}"
        policy_id = self.policy.policy_id if self.policy is not None else "app_group"
        default_mode = (
            "monitor"
            if (self.process_controller is None or self.process_controller.dry_run)
            else "enforcement"
        )

        if self.process_controller is not None:
            actions = self.process_controller.enforce_app_group(
                exceeded_group,
                policy_id=policy_id,
            )
            self.last_enforcement_actions.extend(actions)
            any_emitted = False
            for action in actions:
                details = {
                    "policy_id": action.policy_id,
                    "group_id": exceeded_group.id,
                    "group_name": exceeded_group.name,
                    "pid": action.pid,
                    "reason": reason_text,
                    "terminated": action.terminated,
                    "mode": action.mode,
                }
                if action.error:
                    details["error"] = action.error
                if self._log_blocked_app_event(
                    now=now,
                    policy_id=action.policy_id,
                    pid=action.pid,
                    process_name=action.process_name,
                    reason=reason_text,
                    terminated=action.terminated,
                    details=details,
                ):
                    any_emitted = True
            if not actions and not sample_is_protected:
                if self._log_blocked_app_event(
                    now=now,
                    policy_id=policy_id,
                    pid=None,
                    process_name=sample.app_name,
                    reason=reason_text,
                    terminated=False,
                    details={
                        "policy_id": policy_id,
                        "group_id": exceeded_group.id,
                        "group_name": exceeded_group.name,
                        "reason": reason_text,
                        "terminated": False,
                        "mode": default_mode,
                    },
                ):
                    any_emitted = True
            if any_emitted and self.notifier is not None and not sample_is_protected:
                self.notifier.notify_app_blocked(sample.app_name, reason_text)
        elif not sample_is_protected:
            emitted = self._log_blocked_app_event(
                now=now,
                policy_id=policy_id,
                pid=None,
                process_name=sample.app_name,
                reason=reason_text,
                terminated=False,
                details={
                    "policy_id": policy_id,
                    "group_id": exceeded_group.id,
                    "group_name": exceeded_group.name,
                    "reason": reason_text,
                    "terminated": False,
                    "mode": "monitor",
                },
            )
            if emitted and self.notifier is not None:
                self.notifier.notify_app_blocked(sample.app_name, reason_text)

    def _sync_pending_events(self, now: datetime) -> None:
        if not self.backend_url:
            return
        if (
            self.last_sync_attempt is not None
            and (now - self.last_sync_attempt).total_seconds() < self.poll_seconds
        ):
            return
        self.last_sync_attempt = now
        events = self.store.pending_events()
        if not events:
            return

        headers = {"Content-Type": "application/json"}
        if self.device_token_provider:
            token = self.device_token_provider()
            if token:
                headers["Authorization"] = f"Bearer {token}"

        try:
            response = requests.post(
                self.backend_url,
                json={"device_id": self.store.device_id, "events": events},
                headers=headers,
                timeout=3,
            )
            if not 200 <= response.status_code < 300:
                raise requests.exceptions.HTTPError(
                    f"Backend trả về mã HTTP {response.status_code}"
                )
        except requests.exceptions.RequestException as error:
            self.store.log_event(
                "event_sync_failed",
                now,
                details={"error": str(error)},
                dedupe_key=f"event_sync_failed:{now.date().isoformat()}",
            )
            print(f"[CẢNH BÁO] Không đồng bộ được event; giữ trong SQLite: {error}")
            return

        self.store.mark_events_synced([event["event_id"] for event in events], now)
