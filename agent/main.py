"""OpenGuard Kids Windows Agent - Main entry point."""

import argparse
import asyncio
from dataclasses import replace
import json
import multiprocessing
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, MutableMapping, Optional, TextIO

if __package__ in (None, "") and not getattr(sys, "frozen", False):
    _REPO_ROOT_STR = str(Path(__file__).resolve().parents[1])
    if _REPO_ROOT_STR not in sys.path:
        sys.path.insert(0, _REPO_ROOT_STR)

from agent.config import (
    AgentConfig,
    get_config_path,
    load_child_id,
    load_device_id,
)
from agent.core.activity import WindowsActivitySource
from agent.core.classification import load_classification_dataset
from agent.core.dns_proxy import (
    DEFAULT_UPSTREAM_DNS,
    DNSPolicyFilter,
    LocalDNSProxy,
    WindowsDNSConfigurator,
    resolve_safe_upstream,
)
from agent.core.http_client import HTTPClient
from agent.core.logging import setup_logging, get_logger
from agent.core.process_controller import ProcessController
from agent.service.agent_service import AgentService, PolicySource
from agent.service.backend_sync import CommandState, submit_access_request
from agent.service.pairing import (
    PairingResult,
    verify_pairing_code,
    check_pairing_status,
    clear_pairing,
    refresh_device_tokens,
)
from agent.service.windows_service import (
    install_background_service,
    uninstall_background_service,
)
from agent.storage.credentials import CredentialStorageError, load_device_token
from agent.storage.event_store import EventStore, get_default_database_path
from agent.tray.kid_companion import KidCompanionUI, prompt_pairing_gui
from agent.tray.tray_app import AgentTrayApp, NotificationDispatcher

logger = get_logger("main")

RUNTIME_ENV_FILENAME = "runtime_env.json"

# Strictly non-secret public runtime configuration keys permitted in runtime_env.json.
ALLOWED_RUNTIME_ENV_KEYS: frozenset[str] = frozenset(
    {
        "OGK_BACKEND_URL",
        "OGK_ED25519_PUBLIC_KEY_PEM",
        "OGK_ED25519_KEY_ID",
        "OGK_CHILD_ID",
        "OGK_DEVICE_NAME",
        "OGK_ENV",
        "OGK_LOG_LEVEL",
        "OGK_HTTP_TIMEOUT",
        "OGK_AGENT_VERSION",
        "OGK_TLS_PINS_SHA256",
        "OGK_DNS_INTERFACE",
        "OGK_DNS_UPSTREAM",
        "OPENGUARD_AGENT_POLL_SECONDS",
    }
)


def get_runtime_env_candidate_paths() -> List[Path]:
    """Return ordered `runtime_env.json` lookup paths.

    In normal Python/CLI runs, checks `%LOCALAPPDATA%\\OpenGuardKids\\agent\\runtime_env.json`.
    In frozen PyInstaller `.exe` runs, also checks beside `OpenGuardKids.exe`
    (`C:\\Program Files\\OpenGuardKids\\runtime_env.json`) and `%PROGRAMDATA%` so a
    multi-user family Windows PC (Admin parent installer + Standard-user child login)
    resolves public runtime settings reliably.
    """
    candidates: List[Path] = [get_config_path() / RUNTIME_ENV_FILENAME]
    if getattr(sys, "frozen", False):
        exe_path = getattr(sys, "executable", None)
        if exe_path:
            exe_candidate = Path(exe_path).resolve().parent / RUNTIME_ENV_FILENAME
            if exe_candidate not in candidates:
                candidates.append(exe_candidate)
        if os.name == "nt":
            program_data = Path(os.getenv("PROGRAMDATA", r"C:\ProgramData"))
            pd_candidate = program_data / "OpenGuardKids" / "agent" / RUNTIME_ENV_FILENAME
            if pd_candidate not in candidates:
                candidates.append(pd_candidate)
    return candidates


def load_runtime_env_file(
    path: Optional[Path] = None,
    environ: Optional[MutableMapping[str, str]] = None,
) -> Dict[str, str]:
    """Load optional local non-secret runtime settings from `runtime_env.json`.

    Fills unset (or blank) environment variables from `ALLOWED_RUNTIME_ENV_KEYS`
    without ever overriding explicit values already present in `environ` / `os.environ`.
    """
    candidate_paths = [path] if path is not None else get_runtime_env_candidate_paths()
    target_env = environ if environ is not None else os.environ

    applied: Dict[str, str] = {}
    for target_path in candidate_paths:
        if not target_path.exists():
            continue

        try:
            raw_payload = json.loads(target_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError) as error:
            logger.warning("Ignoring unreadable runtime_env.json at %s: %s", target_path, error)
            continue

        if not isinstance(raw_payload, dict):
            logger.warning("Ignoring invalid runtime_env.json (expected JSON object): %s", target_path)
            continue

        for raw_key, raw_val in raw_payload.items():
            key = str(raw_key or "").strip()
            if key not in ALLOWED_RUNTIME_ENV_KEYS:
                continue
            if raw_val is None or isinstance(raw_val, (dict, list)):
                continue
            if isinstance(raw_val, bool):
                val = "1" if raw_val else "0"
            else:
                val = str(raw_val).strip()
            if not val:
                continue
            existing = target_env.get(key)
            if existing is not None and str(existing).strip() != "":
                continue
            target_env[key] = val
            applied[key] = val

    return applied


def ensure_safe_stdio(log_dir: Optional[Path] = None) -> Optional[TextIO]:
    """Ensure `sys.stdout` and `sys.stderr` are never `None` under `pythonw.exe`.

    Under Windows `pythonw.exe`, standard streams are `None`, which causes any
    `print()` or console handler write to raise `AttributeError`. Redirects any
    missing stream to `%LOCALAPPDATA%\\OpenGuardKids\\agent_gui.log` (or `os.devnull`
    if the log directory is read-only).
    """
    if sys.stdout is not None and sys.stderr is not None:
        return None

    fallback_stream: Optional[TextIO] = None
    candidate_dir = log_dir
    if candidate_dir is None:
        local_app_data = os.getenv("LOCALAPPDATA")
        candidate_dir = (
            Path(local_app_data) / "OpenGuardKids"
            if local_app_data
            else get_config_path()
        )

    try:
        candidate_dir.mkdir(parents=True, exist_ok=True)
        fallback_stream = open(
            candidate_dir / "agent_gui.log",
            "a",
            encoding="utf-8",
            buffering=1,
        )
    except OSError:
        fallback_stream = open(os.devnull, "w", encoding="utf-8")

    if sys.stdout is None:
        sys.stdout = fallback_stream
    if sys.stderr is None:
        sys.stderr = fallback_stream
    return fallback_stream


def print_banner() -> None:
    """Print agent banner."""
    print("=" * 60)
    print("OpenGuard Kids Windows Agent")
    print("Version: 0.1.0")
    print("Privacy-focused parental control agent")
    print("=" * 60)


async def run_pairing(config: AgentConfig) -> int:
    """Run pairing flow."""
    logger.info("Running pairing flow")
    print("\n[Pairing] Starting device pairing...")

    http_client = HTTPClient(
        base_url=config.backend_base_url,
        timeout=config.http_timeout_seconds,
        agent_version=config.agent_version,
        tls_pins_sha256=config.tls_pins_sha256,
        env=config.env,
    )
    async def _refresh_device_callback(failed_token: Optional[str] = None) -> Optional[str]:
        result = await refresh_device_tokens(http_client, stale_access_token=failed_token)
        return result.device_token if result.success else None
    http_client.set_refresh_callback(_refresh_device_callback)

    result = await verify_pairing_code(http_client, config)

    if result.success:
        print(f"\n[Pairing] SUCCESS!")
        print(f"  Device ID: {result.device_id}")
        print(f"  Child ID:  {result.child_id}")
        print(f"  Device Token: [stored securely in DPAPI]")
        print(f"\nAgent is now paired and ready for operation.")
        return 0
    else:
        print(f"\n[Pairing] FAILED!")
        print(f"  Error: {result.error}")
        if result.error_code:
            print(f"  Code: {result.error_code}")

        # Provide helpful hints based on error code
        if result.error_code == 410:
            print("  Hint: Pairing code has expired. Generate a new code from the dashboard.")
        elif result.error_code == 422:
            print("  Hint: Pairing code is invalid or has been exhausted.")
        elif result.error_code == 404:
            print("  Hint: Child not found. Verify OGK_CHILD_ID.")
        elif result.error_code == 503:
            print("  Hint: Cannot connect to backend. Check OGK_BACKEND_URL and network.")

        return 1


async def run_status(config: AgentConfig) -> int:
    """Check pairing status."""
    print("\n[Status] Checking pairing status...")

    paired = await check_pairing_status(config)

    if paired:
        print("  Status: PAIRED")
        print(f"  Config dir: {get_config_path()}")
        return 0
    else:
        print("  Status: NOT PAIRED")
        print("  Run with --pair to pair a new device.")
        return 1


async def run_clear(config: AgentConfig) -> int:
    """Clear pairing data."""
    print("\n[Clear] Clearing pairing data...")
    await clear_pairing(config)
    print("  Pairing data cleared.")
    return 0


def _load_device_token_safe() -> Optional[str]:
    try:
        return load_device_token()
    except CredentialStorageError as error:
        logger.warning("Failed to load device token: %s", error)
        return None


def _resolve_poll_seconds(cli_value: Optional[int]) -> int:
    raw = cli_value if cli_value is not None else int(os.getenv("OPENGUARD_AGENT_POLL_SECONDS", "10"))
    if raw < 1 or raw > 300:
        raise ValueError("poll_seconds must be between 1 and 300.")
    return raw


def _start_tray_or_stop(
    tray_app: "AgentTrayApp",
    stop_event: Optional[asyncio.Event],
) -> bool:
    """Start the tray indicator; stop the agent if it cannot be displayed.

    Returns True when the indicator is running. On failure, sets ``stop_event``
    so the agent exits instead of falling back to hidden/background monitoring.
    """
    started = tray_app.start()
    if not started:
        logger.error("Tray indicator unavailable; stopping agent (no hidden fallback)")
        if stop_event is not None:
            stop_event.set()
    return started


async def _verify_pairing_from_gui(
    config: AgentConfig,
    code: str,
    child_id: str,
    backend_url: str,
    device_name: str,
) -> PairingResult:
    """Execute `verify_pairing_code` for the GUI Pairing Wizard and sync config on success."""
    clean_url = (backend_url or config.backend_base_url or "http://localhost:8000").strip().rstrip("/")
    pairing_cfg = replace(
        config,
        backend_base_url=clean_url,
        pairing_code=code,
        child_id=child_id,
        device_name=device_name,
    )
    temp_client = HTTPClient(
        base_url=pairing_cfg.backend_base_url,
        timeout=pairing_cfg.http_timeout_seconds,
        agent_version=pairing_cfg.agent_version,
        tls_pins_sha256=pairing_cfg.tls_pins_sha256,
        env=pairing_cfg.env,
    )
    result = await verify_pairing_code(temp_client, pairing_cfg)
    if result.success:
        config.backend_base_url = clean_url
        config.child_id = result.child_id or child_id
        config.device_name = device_name
    return result


async def run_agent(
    config: AgentConfig,
    *,
    once: bool = False,
    poll_seconds: Optional[int] = None,
    policy_file: Optional[str] = None,
    db_path: Optional[str] = None,
    enforce: bool = False,
    enable_dns_proxy: bool = False,
    dns_port: int = 53,
    dns_upstream: Optional[str] = None,
    configure_system_dns: bool = False,
    dns_interface: str = "Ethernet",
    enable_tray: bool = False,
    enable_gui: Optional[bool] = None,
    headless_gui: Optional[bool] = None,
    stop_event: Optional[asyncio.Event] = None,
) -> int:
    """Run the TV1 Windows Agent monitoring, enforcement, DNS proxy, tray UI, and backend sync loop."""
    try:
        config.validate_for_operation()
    except ValueError as error:
        logger.error("Startup configuration error: %s", error)
        print(f"\n[Agent] Startup error: {error}")
        return 2

    # Single lifecycle stop event: the tray fail-safe and on_quit coordinate
    # through it so the agent stops (never silently falls back to hidden mode).
    if stop_event is None:
        stop_event = asyncio.Event()

    resolved_poll = _resolve_poll_seconds(poll_seconds)
    resolved_db = db_path or str(get_default_database_path())
    resolved_policy_file = policy_file if policy_file is not None else os.getenv("OPENGUARD_POLICY_FILE", "")
    policy_api_url = os.getenv("OPENGUARD_POLICY_API_URL", "")
    events_api_url = os.getenv("OPENGUARD_BACKEND_API_URL", "")
    resolved_enable_gui = enable_tray if enable_gui is None else bool(enable_gui)
    is_headless_gui = (
        bool(os.getenv("PYTEST_CURRENT_TEST"))
        if headless_gui is None
        else bool(headless_gui)
    )

    previous_disk_child_id = load_child_id()
    freshly_paired = False
    if (
        resolved_enable_gui
        and not once
        and not is_headless_gui
        and _load_device_token_safe() is None
    ):
        logger.info("Device is not paired; opening GUI Pairing Wizard")
        pairing_res = await asyncio.to_thread(
            prompt_pairing_gui,
            config,
            on_verify=lambda code, cid, url, dev: _verify_pairing_from_gui(
                config, code, cid, url, dev
            ),
            headless=False,
        )
        if pairing_res is None or not pairing_res.success:
            logger.info("GUI pairing cancelled by user; exiting cleanly")
            print("\n[Pairing] Pairing cancelled by user. Exiting.")
            return 0
        freshly_paired = True

    device_id = load_device_id() or os.getenv("OPENGUARD_DEVICE_ID", "device_001")
    child_id = load_child_id() or config.child_id or os.getenv("OPENGUARD_CHILD_ID", "child_001")
    runtime_ids: Dict[str, str] = {
        "device_id": device_id,
        "child_id": child_id,
    }

    http_client = HTTPClient(
        base_url=config.backend_base_url,
        timeout=config.http_timeout_seconds,
        agent_version=config.agent_version,
        tls_pins_sha256=config.tls_pins_sha256,
        env=config.env,
    )
    async def _refresh_device_callback_runtime(failed_token: Optional[str] = None) -> Optional[str]:
        result = await refresh_device_tokens(http_client, stale_access_token=failed_token)
        return result.device_token if result.success else None
    http_client.set_refresh_callback(_refresh_device_callback_runtime)
    classification_dataset = load_classification_dataset()
    store = EventStore(filename=resolved_db, device_id=device_id, child_id=child_id)
    if freshly_paired:
        store.clear_active_policy()
        if previous_disk_child_id and previous_disk_child_id != child_id:
            store.clear_all_events()
    dns_filter = DNSPolicyFilter(classification_dataset=classification_dataset)
    process_controller = ProcessController(dry_run=not enforce)
    tray_icon_ref: dict[str, Any] = {"icon": None}
    companion_ref: dict[str, Optional[KidCompanionUI]] = {"ui": None}

    def _tray_notification_sink(title: str, message: str) -> None:
        ui = companion_ref.get("ui")
        if ui is not None:
            try:
                ui.handle_notification(title, message)
            except Exception:
                pass
        icon = tray_icon_ref.get("icon")
        if icon is not None:
            try:
                icon.notify(message, title)
            except Exception:
                pass

    notifier = NotificationDispatcher(sink=_tray_notification_sink)

    service = AgentService(
        store=store,
        activity_source=WindowsActivitySource(),
        policy_source=PolicySource(api_url=policy_api_url, policy_file=resolved_policy_file),
        backend_url=events_api_url,
        poll_seconds=resolved_poll,
        config=config,
        http_client=http_client,
        device_token_provider=_load_device_token_safe,
        process_controller=process_controller,
        dns_filter=dns_filter,
        notifier=notifier,
    )

    # Start WebSocket urgent-command client (best-effort; heartbeat poll remains fallback).
    async def _start_ws_client():
        token = _load_device_token_safe()
        if token:
            await service._ensure_ws_client(token)

    asyncio.create_task(_start_ws_client())

    dns_proxy: Optional[LocalDNSProxy] = None
    dns_configurator = WindowsDNSConfigurator(interface_name=dns_interface)
    system_dns_applied = False
    tray_app: Optional[AgentTrayApp] = None
    companion_ui: Optional[KidCompanionUI] = None
    loop = asyncio.get_running_loop()

    # Startup crash recovery: if a prior run left a stale dns_backup.json, restore original DNS first.
    if dns_configurator.has_stale_backup():
        recovered = dns_configurator.recover_from_stale_backup()
        if recovered:
            print("[DNS Recovery] Restored original Windows DNS from stale backup.")
        else:
            print("[DNS Recovery] Warning: stale DNS backup found; run agent/scripts/restore-dns.ps1 if needed.")

    def _schedule_access_request(request_type: str, requested_value: str, reason: str) -> None:
        token = _load_device_token_safe()
        if not token:
            return
        asyncio.run_coroutine_threadsafe(
            submit_access_request(
                http_client,
                token,
                child_id=runtime_ids["child_id"],
                device_id=runtime_ids["device_id"],
                request_type=request_type,
                requested_value=requested_value,
                reason=reason,
            ),
            loop,
        )

    repair_lock = asyncio.Lock()

    async def _run_live_repair() -> None:
        if repair_lock.locked():
            return
        async with repair_lock:
            previous_child_id = runtime_ids["child_id"]
            await service._stop_ws_client()
            await clear_pairing(config)
            service.backend_online = False
            service.command_state = CommandState()
            if companion_ui is not None:
                companion_ui.refresh_status_once()

            repair_res = await asyncio.to_thread(
                prompt_pairing_gui,
                config,
                on_verify=lambda code, cid, url, dev: _verify_pairing_from_gui(
                    config, code, cid, url, dev
                ),
                headless=is_headless_gui,
                companion_ui=companion_ui,
                default_child_id=previous_child_id,
            )
            if repair_res is None or not repair_res.success:
                if companion_ui is not None:
                    companion_ui.refresh_status_once()
                return

            new_device_id = repair_res.device_id or load_device_id() or runtime_ids["device_id"]
            new_child_id = (
                repair_res.child_id
                or load_child_id()
                or config.child_id
                or runtime_ids["child_id"]
            )
            runtime_ids["device_id"] = new_device_id
            runtime_ids["child_id"] = new_child_id
            store.device_id = new_device_id
            store.child_id = new_child_id
            config.child_id = new_child_id
            http_client.base_url = config.backend_base_url

            store.clear_active_policy()
            if previous_child_id != new_child_id:
                store.clear_all_events()
            service.policy = None
            service._active_policy_checksum = None
            service.last_heartbeat_at = None
            service.last_access_status_check = None
            service._access_request_states.clear()

            new_token = repair_res.device_token or _load_device_token_safe()
            if new_token:
                asyncio.create_task(service._ensure_ws_client(new_token))

            await service.run_cycle(force_sync=True)
            if companion_ui is not None:
                companion_ui.refresh_status_once()
                companion_ui.show_main_window()
            notifier.notify(
                "OpenGuard Kids — Đã ghép nối lại",
                "Máy tính đã kết nối thành công với tài khoản của Bố/Mẹ!",
            )

    try:
        if enable_dns_proxy and not once:
            raw_upstream = dns_upstream or os.getenv("OGK_DNS_UPSTREAM", DEFAULT_UPSTREAM_DNS)
            safe_upstream = resolve_safe_upstream(raw_upstream, listen_port=dns_port)
            dns_proxy = LocalDNSProxy(
                dns_filter,
                listen_port=dns_port,
                upstream_host=safe_upstream,
                on_event=service.record_dns_event,
            )
            bound_port = await dns_proxy.start()
            service.dns_proxy_active = True
            print(f"[DNS Proxy] Listening on 127.0.0.1:{bound_port} (upstream={safe_upstream})")
            if configure_system_dns:
                system_dns_applied = dns_configurator.enable_local_dns("127.0.0.1")
                if system_dns_applied:
                    service.expected_system_dns = "127.0.0.1"
                    service.dns_interface_name = dns_interface
                    print(f"[DNS Proxy] Pointed adapter '{dns_interface}' to 127.0.0.1 (backup saved)")
                else:
                    print(f"[DNS Proxy] Warning: failed to point adapter '{dns_interface}' to 127.0.0.1")

        if resolved_enable_gui and not once:
            companion_ui = KidCompanionUI(
                status_provider=service.get_status_snapshot,
                on_request_extra_time=lambda val, rsn: _schedule_access_request("extra_time", val, rsn),
                on_report_false_positive=lambda val, rsn: _schedule_access_request("false_positive", val, rsn),
            )
            companion_ui.start()
            companion_ref["ui"] = companion_ui

        if enable_tray and not once:
            def _request_stop_from_tray() -> None:
                if stop_event is None:
                    return
                try:
                    if not loop.is_closed() and loop.is_running():
                        loop.call_soon_threadsafe(stop_event.set)
                        return
                except RuntimeError:
                    pass
                stop_event.set()

            tray_app = AgentTrayApp(
                status_provider=service.get_status_snapshot,
                on_open_window=(companion_ui.show_main_window if companion_ui is not None else None),
                on_request_extra_time=lambda val, rsn: _schedule_access_request("extra_time", val, rsn),
                on_report_false_positive=lambda val, rsn: _schedule_access_request("false_positive", val, rsn),
                on_repair=lambda: asyncio.run_coroutine_threadsafe(_run_live_repair(), loop),
                dispatcher=notifier,
                on_quit=_request_stop_from_tray,
                companion_ui=companion_ui,
            )
            _start_tray_or_stop(tray_app, stop_event)
            tray_icon_ref["icon"] = tray_app._icon

        if once:
            sample = await service.run_cycle(force_sync=True)
            logger.info("Completed single agent cycle (state=%s, app=%s)", sample.state, sample.app_name)
            return 0

        print(
            f"\n[Agent] Monitoring started (poll={resolved_poll}s, enforce={enforce}, "
            f"dns_proxy={service.dns_proxy_active}, db={resolved_db})"
        )
        while stop_event is None or not stop_event.is_set():
            await service.run_cycle()
            if stop_event is not None:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=resolved_poll)
                except asyncio.TimeoutError:
                    continue
            else:
                await asyncio.sleep(resolved_poll)
        return 0
    finally:
        if companion_ui is not None:
            companion_ui.stop()
        companion_ref["ui"] = None
        if tray_app is not None:
            tray_app.stop()
        tray_icon_ref["icon"] = None
        await service._stop_ws_client()
        if system_dns_applied or dns_configurator.has_stale_backup():
            dns_configurator.restore_from_backup()
        if dns_proxy is not None:
            dns_proxy.stop()
        store.close()


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="OpenGuard Kids Windows Agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Environment variables:
  OGK_BACKEND_URL         Backend base URL (default: http://localhost:8000)
  OGK_AGENT_VERSION       Agent version (default: 0.1.0)
  OGK_HTTP_TIMEOUT        HTTP timeout in seconds (default: 10.0)
  OGK_PAIRING_CODE        8-character pairing code from dashboard
  OGK_CHILD_ID            Child ID to pair device with
  OGK_DEVICE_NAME         Device name for identification
  OGK_LOG_LEVEL           Log level: DEBUG, INFO, WARNING, ERROR (default: INFO)
  OGK_ENV                 Agent mode: production (default) or development
  OGK_ED25519_PUBLIC_KEY_PEM  Ed25519 public key (base64 PEM) for policy verification; required in production
  OGK_ED25519_KEY_ID      Key ID for policy verification
  OGK_ALLOW_CHECKSUM_ONLY_DEV  Explicit development-only checksum-only fallback (requires OGK_ENV=development)

Examples:
  # Pair a new device
  python -m agent.main --pair

  # Check pairing status
  python -m agent.main --status

  # Clear pairing data (for re-pairing)
  python -m agent.main --clear

  # Run one monitoring + sync cycle
  python -m agent.main --once

  # Run continuous monitoring loop
  python -m agent.main --run
        """,
    )

    parser.add_argument(
        "--pair",
        action="store_true",
        help="Run pairing flow to enroll device",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Check current pairing status",
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Clear pairing data (for re-pairing)",
    )
    parser.add_argument(
        "--config-dir",
        action="store_true",
        help="Show configuration directory path",
    )
    parser.add_argument(
        "--run",
        action="store_true",
        help="Run continuous Windows Agent monitoring and backend sync loop",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single monitoring and sync cycle then exit",
    )
    parser.add_argument(
        "--poll-seconds",
        type=int,
        default=None,
        help="Polling interval in seconds (1-300, default: 10)",
    )
    parser.add_argument(
        "--policy-file",
        type=str,
        default=None,
        help="Optional local JSON policy file for offline/demo fallback",
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Optional path to local SQLite database file",
    )
    parser.add_argument(
        "--enforce",
        action="store_true",
        help="Enable active process termination for blocked apps/quota/lock (default: dry-run logging)",
    )
    parser.add_argument(
        "--enable-dns-proxy",
        action="store_true",
        help="Start local UDP DNS proxy for web category filtering and SafeSearch",
    )
    parser.add_argument(
        "--dns-port",
        type=int,
        default=53,
        help="UDP port for local DNS proxy (default: 53)",
    )
    parser.add_argument(
        "--dns-upstream",
        type=str,
        default=None,
        help="External upstream DNS server IP (default: 1.1.1.1; loopback is refused)",
    )
    parser.add_argument(
        "--configure-system-dns",
        action="store_true",
        help="Backup Windows adapter DNS and point it to 127.0.0.1 while proxy runs (requires Admin)",
    )
    parser.add_argument(
        "--dns-interface",
        type=str,
        default=os.getenv("OGK_DNS_INTERFACE", "Ethernet"),
        help="Windows network adapter name for --configure-system-dns (default: Ethernet)",
    )
    parser.add_argument(
        "--tray",
        action="store_true",
        help="Enable Windows System Tray UI icon and notifications (also enables --gui unless --no-gui)",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Enable Kid Companion desktop GUI and always-on-top popups",
    )
    parser.add_argument(
        "--no-gui",
        action="store_true",
        help="Disable Kid Companion desktop GUI even when --tray is enabled",
    )
    parser.add_argument(
        "--install-service",
        action="store_true",
        help="Install Windows auto-start background service/task",
    )
    parser.add_argument(
        "--uninstall-service",
        action="store_true",
        help="Uninstall Windows auto-start background service/task",
    )

    return parser.parse_args(argv)


async def main() -> int:
    """Main entry point."""
    ensure_safe_stdio()
    load_runtime_env_file()
    args = parse_args()

    # Load configuration
    config = AgentConfig.from_env()

    # Set up logging
    setup_logging(config.log_level)

    print_banner()
    logger.info("Agent starting", extra={"version": config.agent_version})
    logger.info("Backend URL: %s", config.backend_base_url)

    # Show config dir if requested
    if args.config_dir:
        print(f"Config directory: {get_config_path()}")
        return 0

    # Service management commands
    if args.install_service:
        ok, msg = install_background_service()
        print(msg)
        return 0 if ok else 1
    if args.uninstall_service:
        ok, msg = uninstall_background_service()
        print(msg)
        return 0 if ok else 1

    # Default to full Guardy GUI + Tray + DNS Proxy + Enforce mode when launched
    # as a standalone frozen windowless executable (`OpenGuardKids.exe`) without CLI flags;
    # keep `--status` as default for normal CLI/Python invocations.
    if not (args.pair or args.status or args.clear or args.run or args.once):
        if getattr(sys, "frozen", False):
            args.run = True
            args.enforce = True
            args.enable_dns_proxy = True
            args.configure_system_dns = True
            args.tray = True
            if not args.no_gui:
                args.gui = True
        else:
            args.status = True

    # Run requested action
    if args.pair:
        return await run_pairing(config)
    elif args.status:
        return await run_status(config)
    elif args.clear:
        return await run_clear(config)
    elif args.run or args.once:
        enable_gui = bool(args.gui or (args.tray and not args.no_gui))
        return await run_agent(
            config,
            once=args.once,
            poll_seconds=args.poll_seconds,
            policy_file=args.policy_file,
            db_path=args.db_path,
            enforce=args.enforce,
            enable_dns_proxy=args.enable_dns_proxy,
            dns_port=args.dns_port,
            dns_upstream=args.dns_upstream,
            configure_system_dns=args.configure_system_dns,
            dns_interface=args.dns_interface,
            enable_tray=args.tray,
            enable_gui=enable_gui,
        )

    return 0


def cli_entry() -> None:
    """Synchronous entry point for console script and frozen GUI executable."""
    multiprocessing.freeze_support()
    ensure_safe_stdio()
    try:
        exit_code = asyncio.run(main())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        logger.info("Agent interrupted by user")
        print("\n[Agent] Interrupted")
        sys.exit(130)
    except Exception as e:
        logger.exception("Fatal error: %s", e)
        print(f"\n[Agent] Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    cli_entry()
