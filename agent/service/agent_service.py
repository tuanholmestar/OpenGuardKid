"""Core runtime service for TV1 Windows Agent: screen-time tracking, quota/schedule
evaluation, SQLite offline cache/outbox, and Backend heartbeat + policy sync."""

import json
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

import requests

from agent.config import AgentConfig
from agent.core.activity import ActivitySample
from agent.core.http_client import HTTPClient
from agent.core.logging import get_logger
from agent.core.policy import (
    GRACE_PERIOD_SECONDS,
    WARNINGS_MINUTES,
    AgentPolicy,
    parse_policy,
)
from agent.service.heartbeat import HeartbeatResult, send_heartbeat
from agent.service.policy_sync import PolicySyncResult, fetch_active_policy
from agent.storage.event_store import EventStore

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
    """Coordinates activity sampling, quota/schedule rules, local SQLite storage, and sync."""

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

        self.policy: Optional[AgentPolicy] = self._load_cached_policy()
        self.previous_sample: Optional[ActivitySample] = None
        self.previous_at: Optional[datetime] = None
        self._fraction_key = None
        self._fraction_seconds = 0.0
        self.last_policy_refresh: Optional[datetime] = None
        self.last_sync_attempt: Optional[datetime] = None
        self.last_heartbeat_at: Optional[datetime] = None
        self.pending_commands: List[Dict[str, Any]] = []

    def _load_cached_policy(self) -> Optional[AgentPolicy]:
        saved_policy = self.store.load_policy()
        return parse_policy(saved_policy) if saved_policy else None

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

    def poll_once(self, now: Optional[datetime] = None) -> ActivitySample:
        now = now or datetime.now(timezone.utc)
        if now.tzinfo is None:
            raise ValueError("Thời gian poll phải có múi giờ.")

        self.refresh_policy(now)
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

        if previous is not None and previous_at is not None:
            self._record_elapsed_usage(previous, previous_at, now)

        if self.policy:
            self._evaluate_policy(sample, now)

        self.previous_sample = sample
        self.previous_at = now
        self._sync_pending_events(now)
        return sample

    async def sync_with_backend(
        self,
        now: Optional[datetime] = None,
        *,
        force: bool = False,
    ) -> Optional[HeartbeatResult]:
        """Send POST /api/heartbeat and fetch GET /api/agent/policy when updated."""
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

        device_token = self.device_token_provider()
        if not device_token:
            logger.debug("Skipping backend sync: agent is not paired (no device token)")
            return None

        self.last_heartbeat_at = now
        local_date = (
            self.policy.local_date(now) if self.policy else now.astimezone().date()
        )
        used_today_min = self.store.daily_usage_seconds(local_date) // 60
        current_version = self.policy.version if self.policy else 0
        is_locked = (
            self.previous_sample.state == "locked"
            if self.previous_sample is not None
            else None
        )

        hb_result = await send_heartbeat(
            self.http_client,
            device_token,
            policy_version=current_version,
            used_today_min=used_today_min,
            is_locked=is_locked,
            agent_version=self.config.agent_version,
        )

        if not hb_result.success:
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

        if hb_result.commands:
            self.pending_commands.extend(hb_result.commands)
            for cmd in hb_result.commands:
                self.store.log_event(
                    "remote_command_received",
                    now,
                    subject=str(cmd.get("command", "unknown")),
                    details={"command": cmd},
                )

        needs_policy = (
            hb_result.policy_updated
            or self.policy is None
            or (hb_result.policy_version > 0 and hb_result.policy_version != current_version)
        )
        if needs_policy:
            await self.sync_policy_from_backend(now, device_token=device_token)

        return hb_result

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
        result = await fetch_active_policy(self.http_client, self.config, token)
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
        self.store.save_policy(
            result.policy.to_dict(),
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

    async def run_cycle(
        self,
        now: Optional[datetime] = None,
        *,
        force_sync: bool = False,
    ) -> ActivitySample:
        """Run one complete runtime cycle: backend sync (if paired) + local poll."""
        now = now or datetime.now(timezone.utc)
        await self.sync_with_backend(now, force=force_sync)
        return self.poll_once(now)

    def _record_elapsed_usage(
        self,
        previous: ActivitySample,
        previous_at: datetime,
        now: datetime,
    ) -> None:
        if previous.state != "active" or not previous.app_name:
            return

        elapsed = (now - previous_at).total_seconds()
        if elapsed <= 0 or elapsed > self.poll_seconds * 2:
            self._fraction_key = None
            self._fraction_seconds = 0.0
            return

        local_date = (
            self.policy.local_date(previous_at)
            if self.policy
            else previous_at.astimezone().date()
        )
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

    def _evaluate_policy(self, sample: ActivitySample, now: datetime) -> None:
        assert self.policy is not None
        local_date = self.policy.local_date(now)
        usage_seconds = self.store.daily_usage_seconds(local_date)
        quota_seconds = (
            self.policy.quota_for(now.astimezone(ZoneInfo(self.policy.timezone))) * 60
        )
        remaining_seconds = quota_seconds - usage_seconds
        policy_id = self.policy.policy_id

        if sample.state == "active" and not self.policy.is_allowed_at(now):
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

        if quota_seconds > 0:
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

        if usage_seconds >= quota_seconds:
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
            if grace_elapsed >= GRACE_PERIOD_SECONDS:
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
