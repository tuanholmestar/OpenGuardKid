"""Windows Process Controller for enforcing app rules, group limits, quota, schedule, and lock."""

import hashlib
import os
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

import psutil

from agent.core.app_groups import is_sha256_identifier, normalize_app_identifier
from agent.core.logging import get_logger
from agent.core.policy import AgentPolicy

logger = get_logger("process_controller")


# Critical Windows system processes that must NEVER be terminated by the agent.
PROTECTED_PROCESSES: Set[str] = {
    "system",
    "system idle process",
    "registry",
    "memory compression",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "lsm.exe",
    "svchost.exe",
    "winlogon.exe",
    "dwm.exe",
    "explorer.exe",
    "fontdrvhost.exe",
    "sihost.exe",
    "taskhostw.exe",
    "runtimebroker.exe",
    "ctfmon.exe",
    "conhost.exe",
    "searchindexer.exe",
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "shellexperiencehost.exe",
    "applicationframehost.exe",
    "msmpeng.exe",
    "securityhealthservice.exe",
    "securityhealthsystray.exe",
    "audiodg.exe",
    "spoolsv.exe",
    "dllhost.exe",
    "wmiprvse.exe",
    "taskmgr.exe",
    "lsaiso.exe",
    "ntoskrnl.exe",
    "openguardkids.exe",
}

GROUP_NAME_MAP: Dict[str, str] = {
    "study": "study",
    "học tập": "study",
    "games": "games",
    "trò chơi": "games",
    "entertainment": "entertainment",
    "giải trí": "entertainment",
    "other": "other",
    "khác": "other",
}


def normalize_group_name(group: Optional[str]) -> str:
    """Normalize Vietnamese/English app group names to canonical keys."""
    if not group:
        return "other"
    return GROUP_NAME_MAP.get(group.strip().casefold(), "other")


@dataclass(frozen=True)
class ProcessInfo:
    """Lightweight snapshot of a running process."""

    pid: int
    name: str
    exe: Optional[str] = None


@dataclass(frozen=True)
class EnforcementAction:
    """Record of an enforcement decision taken against a process."""

    pid: int
    process_name: str
    reason: str
    policy_id: str
    terminated: bool
    error: Optional[str] = None
    mode: str = "enforcement"


def _compute_file_sha256(path: str) -> Optional[str]:
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest().lower()
    except OSError:
        return None


class _BoundOrStaticTerminate:
    """Descriptor allowing `_default_terminate` to be called on an instance or class."""

    def __init__(self, func: Callable[[Optional["ProcessController"], int], Tuple[bool, Optional[str]]]):
        self._func = func

    def __get__(self, obj: Optional["ProcessController"], objtype: Any = None) -> Callable[..., Tuple[bool, Optional[str]]]:
        if obj is None:
            def _unbound(*args: Any) -> Tuple[bool, Optional[str]]:
                if len(args) == 1:
                    return self._func(None, int(args[0]))
                return self._func(args[0], int(args[1]))

            return _unbound
        return lambda pid: self._func(obj, int(pid))


class ProcessController:
    """Enforces app blocking rules, group limits, schedule windows, quota, and remote lock."""

    def __init__(
        self,
        *,
        protected_processes: Optional[Iterable[str]] = None,
        protected_pids: Optional[Iterable[int]] = None,
        process_enumerator: Optional[Callable[[], List[ProcessInfo]]] = None,
        terminator: Optional[Callable[[int], Tuple[bool, Optional[str]]]] = None,
        hash_provider: Optional[Callable[[str], Optional[str]]] = None,
        dry_run: bool = False,
    ):
        self.protected_processes: Set[str] = {
            name.casefold()
            for name in (protected_processes if protected_processes is not None else PROTECTED_PROCESSES)
        }
        default_pids = {os.getpid()}
        try:
            default_pids.add(os.getppid())
        except Exception:
            pass
        self.protected_pids: Set[int] = set(protected_pids) if protected_pids is not None else default_pids
        self._enumerate = process_enumerator or self._default_enumerate
        self._terminate = terminator or self._default_terminate
        self._hash_provider = hash_provider or self._cached_sha256
        self._hash_cache: Dict[Tuple[str, float, int], Optional[str]] = {}
        self.dry_run = dry_run

    def _cached_sha256(self, exe_path: str) -> Optional[str]:
        try:
            stat = os.stat(exe_path)
            cache_key = (exe_path, stat.st_mtime, stat.st_size)
        except OSError:
            return None
        if cache_key not in self._hash_cache:
            self._hash_cache[cache_key] = _compute_file_sha256(exe_path)
        return self._hash_cache[cache_key]

    @staticmethod
    def _default_enumerate() -> List[ProcessInfo]:
        result: List[ProcessInfo] = []
        for proc in psutil.process_iter(["pid", "name", "exe"]):
            try:
                info = proc.info
                name = info.get("name")
                pid = info.get("pid")
                if not name or not pid:
                    continue
                result.append(ProcessInfo(pid=int(pid), name=str(name), exe=info.get("exe")))
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return result

    @_BoundOrStaticTerminate
    def _default_terminate(self: Optional["ProcessController"], pid: int) -> Tuple[bool, Optional[str]]:
        if self is not None:
            protected_names = self.protected_processes
            protected_pids = self.protected_pids
        else:
            protected_names = {name.casefold() for name in PROTECTED_PROCESSES}
            protected_pids = {os.getpid()}
            try:
                protected_pids.add(os.getppid())
            except Exception:
                pass

        if pid in protected_pids or pid <= 4:
            return False, f"Protected PID: {pid}"

        try:
            proc = psutil.Process(pid)
        except psutil.NoSuchProcess:
            return True, None
        except psutil.AccessDenied as error:
            return False, f"Access denied: {error}"
        except Exception as error:  # noqa: BLE001
            return False, str(error)

        try:
            proc_name = proc.name() if callable(getattr(proc, "name", None)) else str(getattr(proc, "name", "") or "")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            proc_name = ""
        if isinstance(proc_name, str) and proc_name and proc_name.casefold() in protected_names:
            return False, f"Protected process: {proc_name}"

        # 1. Enumerate and terminate child processes first (skipping protected processes/PIDs).
        targeted_children: List[Any] = []
        try:
            raw_children = proc.children(recursive=True) or []
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            raw_children = []
        except Exception:  # noqa: BLE001
            raw_children = []

        for child in raw_children:
            child_pid = getattr(child, "pid", None)
            if isinstance(child_pid, int) and (child_pid in protected_pids or child_pid <= 4):
                continue
            try:
                c_name = child.name() if callable(getattr(child, "name", None)) else str(getattr(child, "name", "") or "")
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                c_name = ""
            if isinstance(c_name, str) and c_name and c_name.casefold() in protected_names:
                continue
            try:
                child.terminate()
                targeted_children.append(child)
            except psutil.NoSuchProcess:
                continue
            except psutil.AccessDenied as error:
                logger.warning("Access denied terminating child pid=%s: %s", child_pid, error)
            except Exception as error:  # noqa: BLE001
                logger.warning("Error terminating child pid=%s: %s", child_pid, error)

        # 2. Terminate target parent process.
        try:
            proc.terminate()
        except psutil.NoSuchProcess:
            pass
        except psutil.AccessDenied as error:
            return False, f"Access denied: {error}"
        except Exception as error:  # noqa: BLE001
            return False, str(error)

        # 3. Wait up to 2.0s across children + parent, then kill() any survivors.
        deadline = time.monotonic() + 2.0
        for target in [*targeted_children, proc]:
            remaining = max(0.0, deadline - time.monotonic())
            try:
                target.wait(timeout=remaining)
            except psutil.TimeoutExpired:
                try:
                    target.kill()
                    try:
                        target.wait(timeout=0.5)
                    except (psutil.TimeoutExpired, psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
                except psutil.NoSuchProcess:
                    pass
                except psutil.AccessDenied as error:
                    if target is proc:
                        return False, f"Access denied: {error}"
                    logger.warning(
                        "Access denied killing child pid=%s: %s",
                        getattr(target, "pid", "?"),
                        error,
                    )
                except Exception as error:  # noqa: BLE001
                    if target is proc:
                        return False, str(error)
            except psutil.NoSuchProcess:
                pass
            except psutil.AccessDenied as error:
                if target is proc:
                    return False, f"Access denied: {error}"
            except Exception as error:  # noqa: BLE001
                if target is proc:
                    return False, str(error)

        # 4. Verify process is genuinely no longer running before claiming success.
        try:
            still_running = bool(proc.is_running())
        except psutil.NoSuchProcess:
            still_running = False
        except psutil.AccessDenied as error:
            return False, f"Access denied: {error}"
        except Exception as error:  # noqa: BLE001
            return False, str(error)

        if still_running:
            return False, f"Process {pid} is still running after termination attempt"
        return True, None

    def is_protected(self, proc: ProcessInfo) -> bool:
        """Return True if the process must never be terminated."""
        if proc.pid in self.protected_pids or proc.pid <= 4:
            return True
        return proc.name.casefold() in self.protected_processes

    def _match_app_rule(
        self,
        proc: ProcessInfo,
        app_rules: Iterable[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        proc_name_cf = proc.name.casefold()
        proc_hash: Optional[str] = None
        hash_computed = False

        for rule in app_rules:
            rule_name = str(rule.get("process_name", "")).strip().casefold()
            if rule_name and rule_name == proc_name_cf:
                return rule

            rule_sha = str(rule.get("sha256", "")).strip().lower()
            if rule_sha and proc.exe:
                if not hash_computed:
                    proc_hash = self._hash_provider(proc.exe)
                    hash_computed = True
                if proc_hash and proc_hash == rule_sha:
                    return rule
        return None

    def _group_limit_exceeded(
        self,
        group_key: str,
        policy: AgentPolicy,
        usage_by_app_seconds: Dict[str, int],
    ) -> bool:
        limits = policy.group_limits or {}
        if not limits:
            return False
        if group_key == "study":
            if limits.get("study_unlimited", False):
                return False
            limit_min = limits.get("study_min")
        elif group_key == "games":
            limit_min = limits.get("games_min")
        elif group_key == "entertainment":
            limit_min = limits.get("entertainment_min")
        else:
            return False

        if limit_min is None:
            return False

        group_apps = {
            str(rule.get("process_name", "")).strip().casefold()
            for rule in policy.app_rules
            if normalize_group_name(rule.get("group")) == group_key
        }
        group_usage_sec = sum(
            sec
            for app_name, sec in usage_by_app_seconds.items()
            if app_name.casefold() in group_apps
        )
        return group_usage_sec >= int(limit_min) * 60

    def evaluate_process(
        self,
        proc: ProcessInfo,
        policy: AgentPolicy,
        *,
        usage_by_app_seconds: Optional[Dict[str, int]] = None,
        device_locked: bool = False,
        schedule_closed: bool = False,
        quota_exceeded: bool = False,
        paused: bool = False,
    ) -> Optional[str]:
        """Return blocking reason string if process should be terminated, else None."""
        if self.is_protected(proc):
            return None

        # Remote lock always overrides pause
        if device_locked:
            return "device_locked"

        # If monitoring/enforcement is paused by parent (pause_2h), skip policy blocks
        if paused:
            return None

        matched_rule = self._match_app_rule(proc, policy.app_rules)
        if matched_rule and bool(matched_rule.get("blocked", False)):
            return "app_rule_blocked"

        if matched_rule:
            group_key = normalize_group_name(matched_rule.get("group"))
            if self._group_limit_exceeded(group_key, policy, usage_by_app_seconds or {}):
                return f"group_limit_exceeded:{group_key}"

        if schedule_closed:
            return "schedule_closed"

        if quota_exceeded:
            return "quota_exceeded"

        return None

    def resolve_executable_sha256(self, app_name: str) -> Optional[str]:
        """Resolve lowercase SHA-256 hash for a running process matching `app_name`."""
        target = (app_name or "").strip().casefold()
        if not target:
            return None
        for proc in self._enumerate():
            if proc.name.casefold() == target and proc.exe:
                digest = self._hash_provider(proc.exe)
                if digest:
                    return normalize_app_identifier(digest)
        return None

    def enforce_app_group(
        self,
        group: Any,
        *,
        policy_id: str = "app_group",
    ) -> List[EnforcementAction]:
        """Terminate running processes belonging to an exceeded limited custom app group.

        Unlimited groups (`daily_limit_min=None`), `PROTECTED_PROCESSES`, and own/parent
        PIDs are never terminated. Respects `self.dry_run`.
        """
        if group is None or getattr(group, "daily_limit_min", None) is None:
            return []

        sha_idents: Set[str] = set()
        name_idents: Set[str] = set()
        for ident in getattr(group, "app_identifiers", ()) or ():
            norm = normalize_app_identifier(ident)
            if not norm:
                continue
            if is_sha256_identifier(norm):
                sha_idents.add(norm)
            else:
                name_idents.add(norm)

        if not sha_idents and not name_idents:
            return []

        actions: List[EnforcementAction] = []
        reason = f"app_group_exceeded:{group.id}"
        for proc in self._enumerate():
            if self.is_protected(proc):
                continue

            matched = proc.name.casefold() in name_idents
            if not matched and sha_idents and proc.exe:
                proc_hash = self._hash_provider(proc.exe)
                if proc_hash and normalize_app_identifier(proc_hash) in sha_idents:
                    matched = True
            if not matched:
                continue

            mode = "monitor" if self.dry_run else "enforcement"
            if self.dry_run:
                terminated, error = False, None
            else:
                terminated, error = self._terminate(proc.pid)

            action = EnforcementAction(
                pid=proc.pid,
                process_name=proc.name,
                reason=reason,
                policy_id=policy_id,
                terminated=terminated,
                error=error,
                mode=mode,
            )
            actions.append(action)
            logger.info(
                "App-group enforcement: %s (pid=%d, group=%s, terminated=%s)",
                proc.name,
                proc.pid,
                group.id,
                terminated,
            )

        return actions

    def enforce(
        self,
        policy: AgentPolicy,
        *,
        usage_by_app_seconds: Optional[Dict[str, int]] = None,
        device_locked: bool = False,
        schedule_closed: bool = False,
        quota_exceeded: bool = False,
        paused: bool = False,
        target_process_names: Optional[Set[str]] = None,
    ) -> List[EnforcementAction]:
        """Scan running processes and terminate any violating active policy or lock state.

        When `target_process_names` is provided, global blocks (lock/schedule/quota) only
        target those processes (e.g., the active foreground app), while explicit blocked
        app_rules and group limits still check all running processes.
        """
        actions: List[EnforcementAction] = []
        normalized_targets = (
            {name.casefold() for name in target_process_names if name}
            if target_process_names is not None
            else None
        )

        for proc in self._enumerate():
            reason = self.evaluate_process(
                proc,
                policy,
                usage_by_app_seconds=usage_by_app_seconds,
                device_locked=device_locked,
                schedule_closed=schedule_closed,
                quota_exceeded=quota_exceeded,
                paused=paused,
            )
            if not reason:
                continue

            is_global_reason = reason in {"device_locked", "schedule_closed", "quota_exceeded"}
            if (
                is_global_reason
                and normalized_targets is not None
                and proc.name.casefold() not in normalized_targets
            ):
                continue

            mode = "monitor" if self.dry_run else "enforcement"
            if self.dry_run:
                terminated, error = False, None
            else:
                terminated, error = self._terminate(proc.pid)

            action = EnforcementAction(
                pid=proc.pid,
                process_name=proc.name,
                reason=reason,
                policy_id=policy.policy_id,
                terminated=terminated,
                error=error,
                mode=mode,
            )
            actions.append(action)
            logger.info(
                "Process enforcement: %s (pid=%d, reason=%s, terminated=%s)",
                proc.name,
                proc.pid,
                reason,
                terminated,
            )

        return actions
