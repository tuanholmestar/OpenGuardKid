"""Custom per-app-group daily budget tracking and single-group ownership rules (Wave 2A F1).

Models custom parent-defined app groups with optional daily time budgets (`None` = unlimited),
enforces deterministic single-group ownership per app identifier (no ambiguity or double
counting), matches foreground processes by SHA-256 hash first then normalized process name,
persists daily usage in SQLite `agent_state` (`app_group_usage:<YYYY-MM-DD>`), and resets
automatically on local date rollover.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple, TYPE_CHECKING, Union

from agent.core.logging import get_logger

if TYPE_CHECKING:
    from agent.storage.event_store import EventStore

logger = get_logger("app_groups")

APP_GROUP_USAGE_KEY_PREFIX = "app_group_usage:"
APP_GROUP_RULES_STATE_KEY = "app_group_rules"
_HEX_CHARS = frozenset("0123456789abcdef")


def is_sha256_identifier(value: Optional[str]) -> bool:
    """Return True if `value` is a normalized 64-character lowercase hexadecimal SHA-256 digest."""
    if not value or not isinstance(value, str):
        return False
    cleaned = value.strip().lower()
    return len(cleaned) == 64 and all(ch in _HEX_CHARS for ch in cleaned)


def normalize_app_identifier(raw: Any) -> str:
    """Normalize an app identifier to either a 64-char lowercase hex SHA-256 or lowercase process name."""
    if raw is None:
        return ""
    cleaned = str(raw).strip()
    if not cleaned:
        return ""
    lowered = cleaned.lower()
    if is_sha256_identifier(lowered):
        return lowered
    if "\\" in cleaned or "/" in cleaned:
        cleaned = cleaned.replace("/", "\\").rsplit("\\", 1)[-1].strip()
    return cleaned.casefold()


def _extract_identifiers_from_dict(data: Dict[str, Any]) -> Tuple[str, ...]:
    """Extract normalized app identifiers from flexible backend/dict representations."""
    raw_items: List[Any] = []
    for key in ("app_identifiers", "identifiers", "apps", "members", "items"):
        val = data.get(key)
        if isinstance(val, (list, tuple, set)):
            raw_items.extend(val)
            break
    for extra_key in ("process_names", "sha256_hashes"):
        extra = data.get(extra_key)
        if isinstance(extra, (list, tuple, set)):
            raw_items.extend(extra)

    normalized: List[str] = []
    seen: set[str] = set()
    for item in raw_items:
        candidates: List[Any]
        if isinstance(item, dict):
            candidates = [
                item.get("sha256"),
                item.get("executable_sha256"),
                item.get("app_identifier"),
                item.get("identifier"),
                item.get("process_name"),
                item.get("name"),
            ]
        else:
            candidates = [item]
        for candidate in candidates:
            ident = normalize_app_identifier(candidate)
            if ident and ident not in seen:
                seen.add(ident)
                normalized.append(ident)
    return tuple(normalized)


@dataclass(frozen=True)
class AppGroupRule:
    """Immutable custom app-group definition with optional daily time limit (`None` = unlimited)."""

    id: str
    name: str
    daily_limit_min: Optional[int] = None
    app_identifiers: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        clean_id = str(self.id or "").strip()
        if not clean_id:
            raise ValueError("AppGroupRule.id must be a non-empty string.")
        clean_name = str(self.name or "").strip() or clean_id

        limit_min = self.daily_limit_min
        if limit_min is not None:
            if isinstance(limit_min, bool):
                raise ValueError("AppGroupRule.daily_limit_min must be an integer or None, not bool.")
            limit_int = int(limit_min)
            if limit_int < 0:
                raise ValueError("AppGroupRule.daily_limit_min must be >= 0 or None.")
            limit_min = limit_int

        deduped: List[str] = []
        seen: set[str] = set()
        for raw_ident in self.app_identifiers or ():
            norm = normalize_app_identifier(raw_ident)
            if norm and norm not in seen:
                seen.add(norm)
                deduped.append(norm)

        object.__setattr__(self, "id", clean_id)
        object.__setattr__(self, "name", clean_name)
        object.__setattr__(self, "daily_limit_min", limit_min)
        object.__setattr__(self, "app_identifiers", tuple(deduped))

    @property
    def is_unlimited(self) -> bool:
        return self.daily_limit_min is None

    @property
    def daily_limit_seconds(self) -> Optional[int]:
        if self.daily_limit_min is None:
            return None
        return int(self.daily_limit_min) * 60

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AppGroupRule":
        if not isinstance(data, dict):
            raise TypeError("AppGroupRule.from_dict expects a dict.")
        group_id = str(data.get("id") or data.get("group_id") or "").strip()
        group_name = str(data.get("name") or data.get("group_name") or group_id).strip()

        daily_limit_min: Optional[int]
        if bool(data.get("is_unlimited", False)) or bool(data.get("unlimited", False)):
            daily_limit_min = None
        else:
            raw_limit = None
            for limit_key in ("daily_limit_min", "limit_min", "daily_budget_min", "budget_min"):
                if limit_key in data:
                    raw_limit = data.get(limit_key)
                    break
            daily_limit_min = None if raw_limit is None else int(raw_limit)

        identifiers = _extract_identifiers_from_dict(data)
        return cls(
            id=group_id,
            name=group_name,
            daily_limit_min=daily_limit_min,
            app_identifiers=identifiers,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "daily_limit_min": self.daily_limit_min,
            "app_identifiers": list(self.app_identifiers),
        }


def parse_app_groups(raw: Any) -> List[AppGroupRule]:
    """Parse a backend payload or iterable of group dicts into validated `AppGroupRule` objects."""
    if raw is None:
        return []
    items = raw.get("groups") if isinstance(raw, dict) else raw
    if not isinstance(items, (list, tuple)):
        return []
    parsed: List[AppGroupRule] = []
    for item in items:
        if isinstance(item, AppGroupRule):
            parsed.append(item)
        elif isinstance(item, dict):
            parsed.append(AppGroupRule.from_dict(item))
    return parsed


@dataclass(frozen=True)
class AppGroupStatus:
    """Point-in-time daily budget and usage status for a matched custom app group."""

    group: AppGroupRule
    used_seconds: int
    limit_seconds: Optional[int]
    remaining_seconds: Optional[int]
    exceeded: bool

    @property
    def group_id(self) -> str:
        return self.group.id

    @property
    def group_name(self) -> str:
        return self.group.name

    @property
    def daily_limit_min(self) -> Optional[int]:
        return self.group.daily_limit_min


class AppGroupBudgetTracker:
    """Tracks independent daily active usage seconds per custom app group.

    Invariants:
    - Single-group ownership: each normalized process name or 64-char SHA-256 hash
      maps deterministically to at most ONE group (first-defined group wins).
    - Foreground matching checks SHA-256 hash first (if available), then normalized
      process name, ensuring each active sample accrues seconds to at most ONE group.
    - Unlimited groups (`daily_limit_min=None`) are tracked for usage transparency
      but NEVER report exceeded.
    - Daily usage automatically resets on local date rollover and persists in
      `EventStore` `agent_state` under `app_group_usage:<YYYY-MM-DD>`.
    """

    def __init__(
        self,
        rules: Optional[Iterable[Union[AppGroupRule, Dict[str, Any]]]] = None,
        *,
        store: Optional["EventStore"] = None,
        today: Optional[date] = None,
        date_provider: Optional[Callable[[], date]] = None,
    ) -> None:
        self._store = store
        self._date_provider: Callable[[], date] = (
            date_provider or (lambda: datetime.now().astimezone().date())
        )
        self._rules: Tuple[AppGroupRule, ...] = ()
        self._rules_by_id: Dict[str, AppGroupRule] = {}
        self._sha256_to_group: Dict[str, AppGroupRule] = {}
        self._name_to_group: Dict[str, AppGroupRule] = {}

        if today is not None:
            resolved_today = today.date() if isinstance(today, datetime) else today
            self._using_explicit_dates = True
        else:
            resolved_today = self._date_provider()
            self._using_explicit_dates = False

        self._current_date: date = resolved_today
        self._usage_seconds: Dict[str, int] = {}
        self._usage_fractions: Dict[str, float] = {}

        if rules is not None:
            self.set_rules(rules, persist=True)
        else:
            self._load_rules_from_store()

        self._load_usage_from_store(self._current_date)

    @staticmethod
    def usage_state_key(target_date: date) -> str:
        """Return the `agent_state` key for a given local date (`app_group_usage:<YYYY-MM-DD>`)."""
        return f"{APP_GROUP_USAGE_KEY_PREFIX}{target_date.isoformat()}"

    @property
    def rules(self) -> Tuple[AppGroupRule, ...]:
        return self._rules

    @property
    def current_date(self) -> date:
        return self._current_date

    @property
    def has_sha256_rules(self) -> bool:
        return bool(self._sha256_to_group)

    def set_rules(
        self,
        rules: Iterable[Union[AppGroupRule, Dict[str, Any]]],
        *,
        persist: bool = True,
    ) -> Tuple[AppGroupRule, ...]:
        """Replace configured app-group rules while enforcing single-group ownership per identifier.

        Existing accumulated daily usage seconds for matching `group_id`s are preserved.
        """
        effective_rules: List[AppGroupRule] = []
        rules_by_id: Dict[str, AppGroupRule] = {}
        sha_map: Dict[str, AppGroupRule] = {}
        name_map: Dict[str, AppGroupRule] = {}
        claimed_identifiers: set[str] = set()

        for raw_rule in rules or ():
            parsed = (
                raw_rule
                if isinstance(raw_rule, AppGroupRule)
                else AppGroupRule.from_dict(raw_rule)
            )
            if parsed.id in rules_by_id:
                logger.warning(
                    "Duplicate AppGroupRule id '%s' ignored (keeping first definition)",
                    parsed.id,
                )
                continue

            owned_identifiers: List[str] = []
            for ident in parsed.app_identifiers:
                if ident in claimed_identifiers:
                    logger.warning(
                        "App identifier '%s' already owned by another group; skipping duplicate in '%s'",
                        ident,
                        parsed.id,
                    )
                    continue
                claimed_identifiers.add(ident)
                owned_identifiers.append(ident)

            effective_rule = AppGroupRule(
                id=parsed.id,
                name=parsed.name,
                daily_limit_min=parsed.daily_limit_min,
                app_identifiers=tuple(owned_identifiers),
            )
            effective_rules.append(effective_rule)
            rules_by_id[effective_rule.id] = effective_rule

            for ident in effective_rule.app_identifiers:
                if is_sha256_identifier(ident):
                    sha_map[ident] = effective_rule
                else:
                    name_map[ident] = effective_rule

        self._rules = tuple(effective_rules)
        self._rules_by_id = rules_by_id
        self._sha256_to_group = sha_map
        self._name_to_group = name_map

        if persist and self._store is not None:
            payload = json.dumps(
                [rule.to_dict() for rule in self._rules],
                ensure_ascii=False,
            )
            self._store.set_state(APP_GROUP_RULES_STATE_KEY, payload)

        return self._rules

    def _load_rules_from_store(self) -> None:
        if self._store is None:
            return
        raw = self._store.get_state(APP_GROUP_RULES_STATE_KEY)
        if not raw:
            return
        try:
            decoded = json.loads(raw)
        except (TypeError, ValueError, json.JSONDecodeError) as error:
            logger.warning("Failed to parse persisted app_group_rules: %s", error)
            return
        if not isinstance(decoded, list):
            return
        valid_items: List[Dict[str, Any]] = [item for item in decoded if isinstance(item, dict)]
        self.set_rules(valid_items, persist=False)

    def _load_usage_from_store(self, target_date: date) -> None:
        if self._store is None:
            return
        raw = self._store.get_state(self.usage_state_key(target_date))
        if not raw:
            return
        try:
            decoded = json.loads(raw)
        except (TypeError, ValueError, json.JSONDecodeError) as error:
            logger.warning(
                "Failed to parse persisted app group usage for %s: %s",
                target_date.isoformat(),
                error,
            )
            return
        if not isinstance(decoded, dict):
            return
        loaded: Dict[str, int] = {}
        for group_id, raw_seconds in decoded.items():
            clean_gid = str(group_id or "").strip()
            if not clean_gid or isinstance(raw_seconds, bool):
                continue
            try:
                sec = int(raw_seconds)
            except (TypeError, ValueError):
                continue
            if sec > 0:
                loaded[clean_gid] = sec
        self._usage_seconds = loaded

    def _resolve_date(self, today: Optional[date] = None) -> date:
        if today is not None:
            resolved = today.date() if isinstance(today, datetime) else today
            self._using_explicit_dates = True
            return resolved
        if self._using_explicit_dates:
            return self._current_date
        return self._date_provider()

    def ensure_date(self, today: Optional[date] = None) -> date:
        """Roll over in-memory usage cleanly if local date has changed, reloading from store if present."""
        target_date = self._resolve_date(today)
        if target_date != self._current_date:
            self._current_date = target_date
            self._usage_seconds = {}
            self._usage_fractions = {}
            self._load_usage_from_store(target_date)
        return target_date

    def persist_usage(
        self,
        *,
        today: Optional[date] = None,
        updated_at: Optional[datetime] = None,
    ) -> None:
        """Persist current day's group usage seconds to `EventStore` `agent_state`."""
        if self._store is None:
            return
        target_date = self.ensure_date(today)
        payload = json.dumps(self._usage_seconds, ensure_ascii=False, sort_keys=True)
        self._store.set_state(self.usage_state_key(target_date), payload, updated_at)

    def resolve_group(
        self,
        app_name: Optional[str],
        executable_sha256: Optional[str] = None,
    ) -> Optional[AppGroupRule]:
        """Resolve at most ONE owning group: SHA-256 hash first (if available), else process name."""
        if executable_sha256:
            norm_sha = normalize_app_identifier(executable_sha256)
            if is_sha256_identifier(norm_sha) and norm_sha in self._sha256_to_group:
                return self._sha256_to_group[norm_sha]

        if app_name:
            norm_app = normalize_app_identifier(app_name)
            if norm_app:
                if is_sha256_identifier(norm_app):
                    if norm_app in self._sha256_to_group:
                        return self._sha256_to_group[norm_app]
                elif norm_app in self._name_to_group:
                    return self._name_to_group[norm_app]

        return None

    def _build_status(self, group: AppGroupRule) -> AppGroupStatus:
        used_sec = self._usage_seconds.get(group.id, 0)
        limit_sec = group.daily_limit_seconds
        if limit_sec is None:
            return AppGroupStatus(
                group=group,
                used_seconds=used_sec,
                limit_seconds=None,
                remaining_seconds=None,
                exceeded=False,
            )
        remaining_sec = max(0, limit_sec - used_sec)
        return AppGroupStatus(
            group=group,
            used_seconds=used_sec,
            limit_seconds=limit_sec,
            remaining_seconds=remaining_sec,
            exceeded=used_sec >= limit_sec,
        )

    def record_active_seconds(
        self,
        app_name: Optional[str],
        delta_sec: float,
        executable_sha256: Optional[str] = None,
        today: Optional[date] = None,
    ) -> Optional[AppGroupStatus]:
        """Accrue active foreground seconds to at most ONE matched group and return its status."""
        target_date = self.ensure_date(today)
        group = self.resolve_group(app_name, executable_sha256=executable_sha256)
        if group is None:
            return None

        if delta_sec is not None and float(delta_sec) > 0:
            total_frac = self._usage_fractions.get(group.id, 0.0) + float(delta_sec)
            whole_seconds = int(total_frac)
            self._usage_fractions[group.id] = total_frac - whole_seconds
            if whole_seconds > 0:
                self._usage_seconds[group.id] = (
                    self._usage_seconds.get(group.id, 0) + whole_seconds
                )
                self.persist_usage(today=target_date)

        return self._build_status(group)

    def is_app_group_exceeded(
        self,
        app_name: Optional[str],
        executable_sha256: Optional[str] = None,
        *,
        today: Optional[date] = None,
    ) -> Optional[AppGroupRule]:
        """Return the exceeded limited `AppGroupRule`, or `None` if unlimited, under-limit, or ungrouped."""
        self.ensure_date(today)
        group = self.resolve_group(app_name, executable_sha256=executable_sha256)
        if group is None or group.daily_limit_min is None:
            return None
        limit_sec = group.daily_limit_seconds
        used_sec = self._usage_seconds.get(group.id, 0)
        if limit_sec is not None and used_sec >= limit_sec:
            return group
        return None

    def get_usage_seconds(
        self,
        group_id: str,
        *,
        today: Optional[date] = None,
    ) -> int:
        """Return today's accumulated usage seconds for `group_id`."""
        self.ensure_date(today)
        return self._usage_seconds.get(str(group_id or "").strip(), 0)

    def get_group_status(
        self,
        group_id: str,
        *,
        today: Optional[date] = None,
    ) -> Optional[AppGroupStatus]:
        """Return `AppGroupStatus` for `group_id`, or `None` if unknown."""
        self.ensure_date(today)
        group = self._rules_by_id.get(str(group_id or "").strip())
        if group is None:
            return None
        return self._build_status(group)

    def all_group_statuses(
        self,
        *,
        today: Optional[date] = None,
    ) -> List[AppGroupStatus]:
        """Return current `AppGroupStatus` for all configured groups in order."""
        self.ensure_date(today)
        return [self._build_status(rule) for rule in self._rules]
