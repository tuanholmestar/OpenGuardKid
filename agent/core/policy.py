"""Policy parsing, validation, and schedule/quota evaluation for Windows Agent.

Supports both:
1. Backend API contract (`GET /api/agent/policy` -> `AgentPolicyResponse` / `PolicyResponse`)
2. Local/standalone TV1 JSON policy format (`policy.example.json`)
"""

import os
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


WARNINGS_MINUTES = (10, 5, 1)
GRACE_PERIOD_SECONDS = 60
SLOTS_PER_DAY = 48
DAYS_PER_WEEK = 7
DEFAULT_TIMEZONE = "Asia/Ho_Chi_Minh"


def _default_timezone() -> str:
    return os.getenv("OGK_TIMEZONE", DEFAULT_TIMEZONE).strip() or DEFAULT_TIMEZONE


@dataclass(frozen=True)
class AgentPolicy:
    """Validated runtime policy evaluated by the Windows Agent."""

    policy_id: str
    timezone: str
    weekday_quota_minutes: int
    weekend_quota_minutes: int
    weekly_schedule: Tuple[Tuple[bool, ...], ...]
    version: int = 1
    name: str = ""
    child_id: Optional[str] = None
    group_limits: Dict[str, Any] = field(default_factory=dict)
    app_rules: Tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    blocked_web_categories: Tuple[str, ...] = field(default_factory=tuple)
    safe_search_enabled: bool = True
    blocked_domains: Tuple[str, ...] = field(default_factory=tuple)
    allowed_domains: Tuple[str, ...] = field(default_factory=tuple)

    @classmethod
    def from_backend_payload(
        cls,
        payload: Dict[str, Any],
        default_timezone: Optional[str] = None,
    ) -> "AgentPolicy":
        """Parse a Backend `AgentPolicyResponse` envelope or inner `PolicyResponse` dict."""
        if not isinstance(payload, dict):
            raise ValueError("Policy payload phải là JSON object.")

        if isinstance(payload.get("policy"), dict):
            inner = dict(payload["policy"])
            if "version" not in inner and "policy_version" in payload:
                inner["version"] = payload["policy_version"]
            return cls.from_dict(inner, default_timezone=default_timezone)

        return cls.from_dict(payload, default_timezone=default_timezone)

    @classmethod
    def from_dict(
        cls,
        data: Dict[str, Any],
        default_timezone: Optional[str] = None,
    ) -> "AgentPolicy":
        """Validate and build AgentPolicy from either Backend schema or local TV1 schema."""
        if not isinstance(data, dict):
            raise ValueError("Policy phải là JSON object.")

        # Unwrap Backend AgentPolicyResponse envelope if passed directly
        if isinstance(data.get("policy"), dict) and (
            "policy_id" not in data and "id" not in data
        ):
            return cls.from_backend_payload(data, default_timezone=default_timezone)

        is_backend_format = (
            "weekday_limit_min" in data
            or "weekend_limit_min" in data
            or "schedule_matrix" in data
            or ("id" in data and "policy_id" not in data)
        )

        policy_id = data.get("policy_id") if "policy_id" in data else data.get("id")
        if not isinstance(policy_id, str) or not policy_id.strip():
            raise ValueError("policy_id phải là chuỗi không rỗng.")

        if "timezone" in data and data.get("timezone") is not None:
            timezone_name = data.get("timezone")
        elif is_backend_format:
            timezone_name = default_timezone or _default_timezone()
        else:
            timezone_name = data.get("timezone")

        if not isinstance(timezone_name, str) or not timezone_name.strip():
            raise ValueError("timezone phải là chuỗi không rỗng.")
        timezone_name = timezone_name.strip()
        try:
            ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise ValueError(f"Múi giờ không hợp lệ: {timezone_name}") from error

        if "weekday_quota_minutes" in data:
            weekday_quota = data.get("weekday_quota_minutes")
            cls._validate_quota("weekday_quota_minutes", weekday_quota)
        else:
            weekday_quota = data.get("weekday_limit_min")
            cls._validate_quota("weekday_limit_min", weekday_quota)

        if "weekend_quota_minutes" in data:
            weekend_quota = data.get("weekend_quota_minutes")
            cls._validate_quota("weekend_quota_minutes", weekend_quota)
        else:
            weekend_quota = data.get("weekend_limit_min")
            cls._validate_quota("weekend_limit_min", weekend_quota)

        if "weekly_schedule" in data:
            validated_schedule = cls._validate_schedule(
                data.get("weekly_schedule"),
                field_name="weekly_schedule",
                allow_int_bits=False,
            )
        else:
            validated_schedule = cls._validate_schedule(
                data.get("schedule_matrix"),
                field_name="schedule_matrix",
                allow_int_bits=True,
            )

        version = data.get("version", 1)
        if type(version) is not int or version < 0:
            raise ValueError("version phải là số nguyên không âm.")

        name = data.get("name", "")
        if not isinstance(name, str):
            raise ValueError("name phải là chuỗi.")

        child_id = data.get("child_id")
        if child_id is not None and not isinstance(child_id, str):
            raise ValueError("child_id phải là chuỗi hoặc null.")

        group_limits = data.get("group_limits") or {}
        if not isinstance(group_limits, dict):
            raise ValueError("group_limits phải là object.")

        raw_app_rules = data.get("app_rules") or []
        if not isinstance(raw_app_rules, list) or any(
            not isinstance(item, dict) for item in raw_app_rules
        ):
            raise ValueError("app_rules phải là danh sách object.")

        raw_categories = data.get("blocked_web_categories") or []
        if not isinstance(raw_categories, list) or any(
            not isinstance(item, str) for item in raw_categories
        ):
            raise ValueError("blocked_web_categories phải là danh sách chuỗi.")

        safe_search = data.get("safe_search_enabled", True)
        if type(safe_search) is not bool:
            raise ValueError("safe_search_enabled phải là boolean.")

        raw_blocked_domains = data.get("blocked_domains") or []
        if not isinstance(raw_blocked_domains, list) or any(
            not isinstance(item, str) for item in raw_blocked_domains
        ):
            raise ValueError("blocked_domains phải là danh sách chuỗi.")
        raw_allowed_domains = data.get("allowed_domains") or []
        if not isinstance(raw_allowed_domains, list) or any(
            not isinstance(item, str) for item in raw_allowed_domains
        ):
            raise ValueError("allowed_domains phải là danh sách chuỗi.")

        return cls(
            policy_id=policy_id.strip(),
            timezone=timezone_name,
            weekday_quota_minutes=weekday_quota,
            weekend_quota_minutes=weekend_quota,
            weekly_schedule=validated_schedule,
            version=version,
            name=name,
            child_id=child_id,
            group_limits=dict(group_limits),
            app_rules=tuple(dict(rule) for rule in raw_app_rules),
            blocked_web_categories=tuple(raw_categories),
            safe_search_enabled=safe_search,
            blocked_domains=tuple(raw_blocked_domains),
            allowed_domains=tuple(raw_allowed_domains),
        )

    @staticmethod
    def _validate_quota(name: str, value: Any) -> None:
        if type(value) is not int or value < 0:
            raise ValueError(f"{name} phải là số nguyên không âm.")

    @staticmethod
    def _validate_schedule(
        schedule: Any,
        *,
        field_name: str,
        allow_int_bits: bool,
    ) -> Tuple[Tuple[bool, ...], ...]:
        if not isinstance(schedule, list) or len(schedule) != DAYS_PER_WEEK:
            raise ValueError(f"{field_name} phải có đúng 7 ngày.")

        validated_schedule = []
        for day_index, day in enumerate(schedule):
            if not isinstance(day, list) or len(day) != SLOTS_PER_DAY:
                raise ValueError(
                    f"{field_name}[{day_index}] phải có đúng 48 khung giờ."
                )
            normalized_day = []
            for cell in day:
                if type(cell) is bool:
                    normalized_day.append(cell)
                elif allow_int_bits and type(cell) is int and cell in (0, 1):
                    normalized_day.append(bool(cell))
                else:
                    expected = "0/1 hoặc true/false" if allow_int_bits else "true/false"
                    raise ValueError(
                        f"{field_name}[{day_index}] chỉ được chứa {expected}."
                    )
            validated_schedule.append(tuple(normalized_day))

        return tuple(validated_schedule)

    def quota_for(self, local_time: datetime) -> int:
        if local_time.weekday() < 5:
            return self.weekday_quota_minutes
        return self.weekend_quota_minutes

    def is_allowed_at(self, instant: datetime) -> bool:
        local_time = instant.astimezone(ZoneInfo(self.timezone))
        day_index = local_time.weekday()
        slot_index = local_time.hour * 2 + local_time.minute // 30
        return self.weekly_schedule[day_index][slot_index]

    def local_date(self, instant: datetime) -> date:
        return instant.astimezone(ZoneInfo(self.timezone)).date()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "policy_id": self.policy_id,
            "version": self.version,
            "name": self.name,
            "child_id": self.child_id,
            "timezone": self.timezone,
            "weekday_quota_minutes": self.weekday_quota_minutes,
            "weekend_quota_minutes": self.weekend_quota_minutes,
            "weekly_schedule": [list(day) for day in self.weekly_schedule],
            "group_limits": dict(self.group_limits),
            "app_rules": [dict(rule) for rule in self.app_rules],
            "blocked_web_categories": list(self.blocked_web_categories),
            "safe_search_enabled": self.safe_search_enabled,
            "blocked_domains": list(self.blocked_domains),
            "allowed_domains": list(self.allowed_domains),
        }

    def format_in_timezone(self, instant: datetime) -> str:
        return instant.astimezone(ZoneInfo(self.timezone)).isoformat()


def parse_policy(
    data: Dict[str, Any],
    default_timezone: Optional[str] = None,
) -> AgentPolicy:
    """Validate a policy payload before it becomes active."""
    return AgentPolicy.from_dict(data, default_timezone=default_timezone)
