"""Child-facing desktop companion app for OpenGuard Kids Windows Agent.

Mirrors the playful storybook design of ``dashboard/src/components/ChildView.jsx``
and Guardy mascot from ``dashboard/src/components/PlayfulMascot.jsx`` using
Python's built-in ``tkinter`` (zero extra packages needed on Windows 10 IoT LTSC).

Layout:
- Header: Kid avatar + "Chào <tên bé>!" + status pill + "Cài đặt" toggle button.
- Hero Guardy Card: Bear-cloud shield mascot (4 moods), big remaining-time
  counter, and colorful emerald -> sky -> amber progress bar.
- "Xin Bố/Mẹ" Card: 2 big toggle buttons (Thêm giờ / Mở trang web), quick-pick
  chips, reason chips, message input, inline "Gửi ngay" button + feedback banner,
  and recent sent-request list.
- Collapsible "Xem lịch sử" section: NT1-NT6 privacy summary + safe status log.
- Tucked-away "Cài đặt & Ghép đôi" view: backend URL, dev/prod mode, DNS/enforce
  toggles, pairing form, health check, and Start/Stop Agent control.

Security & Privacy invariants:
- Only non-sensitive settings are persisted to ``gui_settings.json``.
- Device tokens remain exclusively in Windows DPAPI via ``credentials.py``.
- ``AgentConfig.validate_for_operation()`` still fails closed in production.
- Live logs are filtered with ``SensitiveDataFilter`` (no tokens/codes/URLs).
"""

from __future__ import annotations

import asyncio
import json
import os
import queue
import re
import socket
import threading
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from agent.config import (
    ENV_DEVELOPMENT,
    ENV_PRODUCTION,
    AgentConfig,
    get_config_path,
    load_child_id,
    load_device_id,
)
from agent.core.http_client import HTTPClient
from agent.core.logging import SensitiveDataFilter, get_logger
from agent.service.pairing import (
    check_pairing_status,
    clear_pairing,
    refresh_device_tokens,
    verify_pairing_code,
)
from agent.tray.tray_app import PRIVACY_SUMMARY_TEXT, TrayStatusSnapshot

logger = get_logger("gui_app")

# Exact ChildView / PlayfulMascot storybook palette tokens
THEME: Dict[str, str] = {
    "bg_cream": "#FFFDF7",
    "bg_cream_soft": "#FFF9E6",
    "bg_sky": "#E0F2FE",
    "bg_sky_soft": "#F0F9FF",
    "border_sky": "#7DD3FC",
    "bg_amber": "#FEF3C7",
    "bg_amber_soft": "#FFFBEB",
    "border_amber": "#FDE68A",
    "bg_emerald": "#D1FAE5",
    "bg_emerald_soft": "#ECFDF5",
    "border_emerald": "#6EE7B7",
    "bg_indigo_soft": "#EEF2FF",
    "border_indigo": "#C7D2FE",
    "bg_rose": "#FFE4E6",
    "border_rose": "#FDA4AF",
    "card": "#FFFFFF",
    "ink": "#1E293B",
    "ink_indigo": "#1E1B4B",
    "ink_muted": "#475569",
    "ink_subtle": "#64748B",
    "sky": "#0EA5E9",
    "sky_dark": "#0369A1",
    "emerald": "#10B981",
    "emerald_dark": "#059669",
    "amber": "#F59E0B",
    "amber_dark": "#B45309",
    "rose": "#F43F5E",
    "rose_dark": "#BE123C",
    "slate_btn": "#1E293B",
    "slate_pill": "#E2E8F0",
    "track": "#FEF3C7",
}

MASCOT_PALETTES: Dict[str, Dict[str, str]] = {
    "celebrate": {"body": "#FBBF24", "ear": "#F59E0B", "outline": "#D97706", "accent": "#34D399"},
    "wave": {"body": "#38BDF8", "ear": "#0284C7", "outline": "#0369A1", "accent": "#F59E0B"},
    "sleepy": {"body": "#A5B4FC", "ear": "#818CF8", "outline": "#4F46E5", "accent": "#FDE047"},
    "locked": {"body": "#C084FC", "ear": "#9333EA", "outline": "#6D28D9", "accent": "#FBBF24"},
}

# Exact quick-pick chips mirrored from dashboard/src/components/ChildView.jsx
EXTRA_TIME_CHIPS: Tuple[str, ...] = ("+15 phút", "+30 phút", "+45 phút")
DOMAIN_CHIPS: Tuple[str, ...] = ("olm.vn", "vio.edu.vn", "scratch.mit.edu")
REASON_CHIPS: Tuple[str, ...] = (
    "Con cần làm nốt bài tập ạ!",
    "Con đang xem bài giảng trên lớp ạ!",
    "Cho con chơi thêm một chút nhé Bố/Mẹ!",
)

PAIRING_CODE_RE = re.compile(r"^[A-Z0-9]{8}$")
MAX_LOG_LINES = 120
UI_QUEUE_POLL_MS = 250


def get_gui_settings_path() -> Path:
    """Return path to persisted non-sensitive GUI settings JSON."""
    return get_config_path() / "gui_settings.json"


def _default_device_name() -> str:
    try:
        host = socket.gethostname().strip()
        if len(host) >= 2:
            return host[:40]
    except Exception:
        pass
    return "VM-Win10-LTSC"


@dataclass
class GuiSettings:
    """Non-sensitive Agent settings saved between VM launches."""

    backend_url: str = "http://localhost:8000"
    env: str = ENV_DEVELOPMENT
    allow_checksum_only_dev: bool = False
    ed25519_public_key_pem: str = ""
    ed25519_key_id: str = ""
    dns_interface: str = "Ethernet"
    dns_port: int = 53
    dns_upstream: str = "1.1.1.1"
    poll_seconds: int = 10
    enforce: bool = False
    enable_dns_proxy: bool = False
    configure_system_dns: bool = False
    enable_tray: bool = True
    device_name: str = ""
    child_display_name: str = "Bé"

    def __post_init__(self) -> None:
        self.backend_url = (self.backend_url or "http://localhost:8000").strip().rstrip("/")
        env_norm = (self.env or ENV_PRODUCTION).strip().lower()
        self.env = ENV_DEVELOPMENT if env_norm == ENV_DEVELOPMENT else ENV_PRODUCTION
        self.allow_checksum_only_dev = bool(self.allow_checksum_only_dev)
        self.ed25519_public_key_pem = (self.ed25519_public_key_pem or "").strip()
        self.ed25519_key_id = (self.ed25519_key_id or "").strip()
        self.dns_interface = (self.dns_interface or "Ethernet").strip() or "Ethernet"
        try:
            self.dns_port = max(1, min(65535, int(self.dns_port)))
        except (TypeError, ValueError):
            self.dns_port = 53
        self.dns_upstream = (self.dns_upstream or "1.1.1.1").strip() or "1.1.1.1"
        try:
            self.poll_seconds = max(1, min(300, int(self.poll_seconds)))
        except (TypeError, ValueError):
            self.poll_seconds = 10
        self.enforce = bool(self.enforce)
        self.enable_dns_proxy = bool(self.enable_dns_proxy)
        self.configure_system_dns = bool(self.configure_system_dns)
        self.enable_tray = bool(self.enable_tray)
        self.device_name = (self.device_name or _default_device_name()).strip()[:40]
        self.child_display_name = (self.child_display_name or "Bé").strip()[:30] or "Bé"

    @classmethod
    def from_agent_config(cls, config: AgentConfig) -> "GuiSettings":
        """Build default GUI settings seeded from an ``AgentConfig``."""
        return cls(
            backend_url=config.backend_base_url,
            env=config.env,
            allow_checksum_only_dev=config.allow_checksum_only_dev,
            ed25519_public_key_pem=config.ed25519_public_key_pem or "",
            ed25519_key_id=config.ed25519_key_id or "",
            dns_interface=os.getenv("OGK_DNS_INTERFACE", "Ethernet"),
            dns_upstream=os.getenv("OGK_DNS_UPSTREAM", "1.1.1.1"),
            device_name=config.device_name or _default_device_name(),
        )

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "GuiSettings":
        """Create ``GuiSettings`` from a decoded JSON dict, ignoring unknown keys."""
        return cls(
            backend_url=str(data.get("backend_url", "http://localhost:8000")),
            env=str(data.get("env", ENV_PRODUCTION)),
            allow_checksum_only_dev=bool(data.get("allow_checksum_only_dev", False)),
            ed25519_public_key_pem=str(data.get("ed25519_public_key_pem", "")),
            ed25519_key_id=str(data.get("ed25519_key_id", "")),
            dns_interface=str(data.get("dns_interface", "Ethernet")),
            dns_port=data.get("dns_port", 53),
            dns_upstream=str(data.get("dns_upstream", "1.1.1.1")),
            poll_seconds=data.get("poll_seconds", 10),
            enforce=bool(data.get("enforce", False)),
            enable_dns_proxy=bool(data.get("enable_dns_proxy", False)),
            configure_system_dns=bool(data.get("configure_system_dns", False)),
            enable_tray=bool(data.get("enable_tray", True)),
            device_name=str(data.get("device_name", "")),
            child_display_name=str(data.get("child_display_name", "Bé")),
        )

    def to_dict(self) -> Dict[str, Any]:
        """Serialize only non-sensitive settings."""
        return asdict(self)

    def to_agent_config(
        self,
        *,
        child_id: Optional[str] = None,
        pairing_code: Optional[str] = None,
        device_name: Optional[str] = None,
        base_config: Optional[AgentConfig] = None,
    ) -> AgentConfig:
        """Convert GUI settings to an ``AgentConfig`` instance."""
        timeout = base_config.http_timeout_seconds if base_config else float(os.getenv("OGK_HTTP_TIMEOUT", "10.0"))
        version = base_config.agent_version if base_config else os.getenv("OGK_AGENT_VERSION", "0.1.0")
        log_level = base_config.log_level if base_config else os.getenv("OGK_LOG_LEVEL", "INFO")
        tls_pins = base_config.tls_pins_sha256 if base_config else os.getenv("OGK_TLS_PINS_SHA256")
        return AgentConfig(
            backend_base_url=self.backend_url,
            agent_version=version,
            http_timeout_seconds=timeout,
            pairing_code=pairing_code,
            child_id=child_id,
            device_name=device_name or self.device_name,
            log_level=log_level,
            ed25519_public_key_pem=self.ed25519_public_key_pem or None,
            ed25519_key_id=self.ed25519_key_id or None,
            env=self.env,
            allow_checksum_only_dev=(self.env == ENV_DEVELOPMENT and self.allow_checksum_only_dev),
            tls_pins_sha256=tls_pins,
        )


def load_gui_settings(
    path: Optional[Path] = None,
    fallback_config: Optional[AgentConfig] = None,
) -> GuiSettings:
    """Load persisted GUI settings, falling back to env/defaults if missing or invalid."""
    target = path or get_gui_settings_path()
    if target.exists():
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return GuiSettings.from_dict(raw)
        except Exception as exc:
            logger.warning("Failed to read GUI settings (%s); using defaults", exc)
    if fallback_config is not None:
        return GuiSettings.from_agent_config(fallback_config)
    return GuiSettings.from_agent_config(AgentConfig.from_env())


def save_gui_settings(settings: GuiSettings, path: Optional[Path] = None) -> Path:
    """Persist non-sensitive GUI settings to disk."""
    target = path or get_gui_settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(settings.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return target


def validate_pair_inputs(
    child_id: Optional[str],
    pairing_code: Optional[str],
    device_name: Optional[str],
) -> Tuple[bool, str, str, str, str]:
    """Validate and normalize pairing form inputs."""
    cid = (child_id or "").strip()
    code = (pairing_code or "").strip().replace("-", "").replace(" ", "").upper()
    name = (device_name or "").strip()
    if not cid:
        return False, "Vui lòng nhập Child ID (lấy từ GET /children hoặc F12 Network).", "", "", ""
    if not PAIRING_CODE_RE.match(code):
        return False, "Mã ghép đôi phải gồm đúng 8 ký tự chữ IN HOA hoặc số (A-Z, 0-9).", "", "", ""
    if len(name) < 2 or len(name) > 40:
        return False, "Tên máy tính phải dài từ 2 đến 40 ký tự.", "", "", ""
    return True, "", cid, code, name


def compute_progress_pct(used_minutes: int, quota_minutes: int) -> int:
    """Compute bounded usage percentage (0-100)."""
    quota = int(quota_minutes or 0)
    used = max(0, int(used_minutes or 0))
    if quota <= 0:
        return 0
    return min(100, round((used / quota) * 100))


def pick_mascot_mood(snapshot: Optional[TrayStatusSnapshot]) -> str:
    """Mirror ``ChildView.jsx`` mascot mood selection."""
    if snapshot is None:
        return "celebrate"
    if snapshot.is_locked:
        return "locked"
    if snapshot.state == "paused" or snapshot.paused_until is not None:
        return "sleepy"
    if snapshot.quota_minutes > 0 and snapshot.remaining_minutes <= 10:
        return "wave"
    return "celebrate"


def format_request_status_label(status: str) -> str:
    """Mirror ``ChildView.jsx`` request status labels."""
    if status == "approved":
        return "Được đồng ý"
    if status == "rejected":
        return "Hẹn lần sau"
    return "Đang chờ"


def format_status_badge(
    snapshot: Optional[TrayStatusSnapshot],
    *,
    running: bool,
    paired: bool,
) -> Tuple[str, str, str]:
    """Return ``(label, bg_hex, fg_hex)`` for the header status pill."""
    if not paired:
        return "Chưa ghép đôi", THEME["bg_amber"], THEME["amber_dark"]
    if not running:
        return "Đang dừng", THEME["slate_pill"], THEME["ink"]
    if snapshot is not None and snapshot.is_locked:
        return "Đang khóa", THEME["bg_rose"], THEME["rose_dark"]
    if snapshot is not None and (snapshot.state == "paused" or snapshot.paused_until is not None):
        return "Tạm dừng", THEME["bg_amber"], THEME["amber_dark"]
    return "Đang bảo vệ", THEME["bg_emerald"], THEME["emerald_dark"]


def check_backend_health(backend_url: str, timeout: float = 4.0) -> Tuple[bool, str]:
    """Call ``GET /health`` on the configured backend URL."""
    base = (backend_url or "").strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        return False, "URL backend phải bắt đầu bằng http:// hoặc https://"
    try:
        req = urllib.request.Request(f"{base}/health", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if 200 <= status < 300:
                return True, f"Kết nối OK (HTTP {status})"
            return False, f"Backend trả về HTTP {status}"
    except urllib.error.HTTPError as exc:
        return False, f"Backend trả về HTTP {exc.code}"
    except Exception as exc:
        return False, f"Không kết nối được backend: {exc}"


def _sanitize_log(message: str) -> str:
    return SensitiveDataFilter()._sanitize_string(str(message))


def _draw_guardy(canvas: Any, mood: str = "celebrate") -> None:
    """Draw the Guardy bear-cloud shield mascot matching PlayfulMascot.jsx."""
    canvas.delete("all")
    pal = MASCOT_PALETTES.get(mood, MASCOT_PALETTES["celebrate"])
    cx = 60

    # Soft ground shadow
    canvas.create_oval(32, 106, 88, 116, fill="#CBD5E1", outline="")

    # Cute round bear ears with cream inner ear
    canvas.create_oval(18, 14, 44, 40, fill=pal["ear"], outline=pal["outline"], width=1)
    canvas.create_oval(24, 20, 38, 34, fill=THEME["bg_amber"], outline="")
    canvas.create_oval(76, 14, 102, 40, fill=pal["ear"], outline=pal["outline"], width=1)
    canvas.create_oval(82, 20, 96, 34, fill=THEME["bg_amber"], outline="")

    # Shield-cloud guardian body
    canvas.create_polygon(
        cx, 17, 83, 20, 96, 33, 98, 55, 90, 79, 75, 96, cx, 105,
        45, 96, 30, 79, 22, 55, 24, 33, 37, 20,
        smooth=True, fill=pal["body"], outline=pal["outline"], width=2,
    )

    # Cream face panel
    canvas.create_oval(33, 33, 87, 82, fill="#FFFBEB", outline="")

    # Rosy cheeks
    canvas.create_oval(37, 57, 46, 63, fill="#FDA4AF", outline="")
    canvas.create_oval(74, 57, 83, 63, fill="#FDA4AF", outline="")

    if mood in ("sleepy", "locked"):
        # Gentle closed eyes (arcs) + Zzz / moon
        canvas.create_arc(44, 48, 55, 58, start=200, extent=140, style="arc", outline=THEME["ink"], width=2)
        canvas.create_arc(65, 48, 76, 58, start=200, extent=140, style="arc", outline=THEME["ink"], width=2)
        canvas.create_arc(54, 61, 66, 70, start=200, extent=140, style="arc", outline=THEME["ink"], width=2)
        canvas.create_text(98, 22, text="zZ", fill="#6366F1", font=("Segoe UI", 11, "bold"))
    else:
        # Sparkling happy eyes
        canvas.create_oval(44, 45, 54, 56, fill=THEME["ink"], outline="")
        canvas.create_oval(49, 47, 52, 50, fill="#FFFFFF", outline="")
        canvas.create_oval(66, 45, 76, 56, fill=THEME["ink"], outline="")
        canvas.create_oval(71, 47, 74, 50, fill="#FFFFFF", outline="")
        # Big cheerful smile
        canvas.create_arc(51, 56, 69, 71, start=190, extent=160, style="arc", outline=THEME["ink"], width=2)
        # Twinkling sparkles matching celebrate/wave moods
        canvas.create_text(14, 48, text="✦", fill=pal["accent"], font=("Segoe UI", 12, "bold"))
        canvas.create_text(106, 46, text="✦", fill=pal["accent"], font=("Segoe UI", 12, "bold"))


class _AgentWorker:
    """Runs ``agent.main.run_agent`` in a background daemon thread with its own event loop."""

    def __init__(self, *, on_event: Callable[[str, Any], None]) -> None:
        self._on_event = on_event
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._stop_event: Optional[asyncio.Event] = None
        self._lock = threading.Lock()
        self._running = False
        self._request_handler: Optional[Callable[[str, str, str], None]] = None

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._running

    def start(self, settings: GuiSettings, base_config: AgentConfig) -> None:
        with self._lock:
            if self._running:
                return
            self._running = True

        def _runner() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            stop_event = asyncio.Event()
            with self._lock:
                self._loop = loop
                self._stop_event = stop_event

            def _status_cb(snapshot: TrayStatusSnapshot) -> None:
                self._on_event("snapshot", snapshot)

            def _log_cb(msg: str) -> None:
                self._on_event("log", _sanitize_log(msg))

            def _register_requester(fn: Optional[Callable[[str, str, str], None]]) -> None:
                with self._lock:
                    self._request_handler = fn

            exit_code = 0
            try:
                from agent.main import run_agent

                config = settings.to_agent_config(base_config=base_config)
                _log_cb(f"Khởi động Agent -> {config.backend_base_url} (env={config.env})")
                exit_code = loop.run_until_complete(
                    run_agent(
                        config,
                        poll_seconds=settings.poll_seconds,
                        enforce=settings.enforce,
                        enable_dns_proxy=settings.enable_dns_proxy,
                        dns_port=settings.dns_port,
                        dns_upstream=settings.dns_upstream,
                        configure_system_dns=settings.configure_system_dns,
                        dns_interface=settings.dns_interface,
                        enable_tray=settings.enable_tray,
                        stop_event=stop_event,
                        status_callback=_status_cb,
                        log_callback=_log_cb,
                        request_handler_callback=_register_requester,
                    )
                )
                if exit_code != 0:
                    _log_cb(f"Agent dừng với mã lỗi {exit_code}. Kiểm tra mục Cài đặt.")
                else:
                    _log_cb("Agent đã dừng an toàn (đã khôi phục DNS nếu có).")
            except Exception as exc:
                _log_cb(f"Lỗi khi chạy Agent: {exc}")
                exit_code = 1
            finally:
                _register_requester(None)
                loop.close()
                with self._lock:
                    self._loop = None
                    self._stop_event = None
                    self._running = False
                self._on_event("stopped", exit_code)

        self._thread = threading.Thread(target=_runner, name="ogk-agent-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        with self._lock:
            loop = self._loop
            stop_event = self._stop_event
        if loop is not None and stop_event is not None:
            try:
                loop.call_soon_threadsafe(stop_event.set)
            except RuntimeError:
                pass

    def submit_request(self, request_type: str, value: str, reason: str) -> bool:
        with self._lock:
            handler = self._request_handler
        if handler is None:
            return False
        handler(request_type, value, reason)
        return True


def run_gui(initial_config: Optional[AgentConfig] = None) -> int:
    """Launch the ChildView-styled OpenGuard Kids desktop companion app."""
    import tkinter as tk
    from tkinter import messagebox, scrolledtext

    base_config = initial_config or AgentConfig.from_env()
    settings = load_gui_settings(fallback_config=base_config)

    root = tk.Tk()
    root.title("OpenGuard Kids — Guardy của bé")
    root.geometry("560x740")
    root.minsize(480, 600)
    root.configure(bg=THEME["bg_sky_soft"])

    ui_queue: "queue.Queue[Tuple[str, Any]]" = queue.Queue()
    state: Dict[str, Any] = {
        "paired": False,
        "snapshot": None,
        "view": "child",
        "req_type": "extra_time",
        "show_history": False,
        "sent_requests": [],  # List[Dict[str, str]]
    }

    def _enqueue(kind: str, payload: Any) -> None:
        ui_queue.put((kind, payload))

    worker = _AgentWorker(on_event=_enqueue)

    # Bound Tk variables
    v_child_name = tk.StringVar(value=settings.child_display_name)
    v_req_value = tk.StringVar(value=EXTRA_TIME_CHIPS[0])
    v_req_reason = tk.StringVar(value="")

    v_backend = tk.StringVar(value=settings.backend_url)
    v_env = tk.StringVar(value=settings.env)
    v_allow_dev = tk.BooleanVar(value=settings.allow_checksum_only_dev)
    v_key_id = tk.StringVar(value=settings.ed25519_key_id)
    v_enforce = tk.BooleanVar(value=settings.enforce)
    v_dns = tk.BooleanVar(value=settings.enable_dns_proxy)
    v_sys_dns = tk.BooleanVar(value=settings.configure_system_dns)
    v_tray = tk.BooleanVar(value=settings.enable_tray)
    v_iface = tk.StringVar(value=settings.dns_interface)
    v_dns_port = tk.StringVar(value=str(settings.dns_port))
    v_upstream = tk.StringVar(value=settings.dns_upstream)
    v_poll = tk.StringVar(value=str(settings.poll_seconds))

    v_child_id = tk.StringVar(value=load_child_id() or base_config.child_id or "")
    v_pair_code = tk.StringVar(value=base_config.pairing_code or "")
    v_device_name = tk.StringVar(value=settings.device_name)

    def _collect_settings() -> GuiSettings:
        pub_key = txt_pubkey.get("1.0", "end-1c").strip()
        return GuiSettings(
            backend_url=v_backend.get(),
            env=v_env.get(),
            allow_checksum_only_dev=v_allow_dev.get(),
            ed25519_public_key_pem=pub_key,
            ed25519_key_id=v_key_id.get(),
            dns_interface=v_iface.get(),
            dns_port=v_dns_port.get(),
            dns_upstream=v_upstream.get(),
            poll_seconds=v_poll.get(),
            enforce=v_enforce.get(),
            enable_dns_proxy=v_dns.get(),
            configure_system_dns=v_sys_dns.get(),
            enable_tray=v_tray.get(),
            device_name=v_device_name.get(),
            child_display_name=v_child_name.get(),
        )

    def _card(parent: tk.Widget, *, bg: str = THEME["card"], border: str = THEME["border_amber"], padx: int = 18, pady: int = 16) -> tk.Frame:
        return tk.Frame(
            parent, bg=bg, highlightbackground=border, highlightthickness=2, padx=padx, pady=pady
        )

    def _btn(parent: tk.Widget, text: str, command: Callable[[], None], *, bg: str, fg: str = "#FFFFFF", active_bg: str = "", font_size: int = 10, pady: int = 8, padx: int = 14) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=active_bg or bg,
            activeforeground=fg,
            relief=tk.FLAT,
            bd=0,
            cursor="hand2",
            font=("Segoe UI", font_size, "bold"),
            padx=padx,
            pady=pady,
        )

    # ---------------- Header (matches ChildView.jsx) ----------------
    header = tk.Frame(root, bg=THEME["card"], highlightbackground=THEME["border_amber"], highlightthickness=1, padx=16, pady=10)
    header.pack(fill=tk.X)

    avatar_canvas = tk.Canvas(header, width=38, height=38, bg=THEME["card"], highlightthickness=0)
    avatar_canvas.pack(side=tk.LEFT, padx=(0, 10))
    avatar_initial_id = [None]

    def _draw_avatar() -> None:
        avatar_canvas.delete("all")
        avatar_canvas.create_oval(2, 2, 36, 36, fill=THEME["bg_sky"], outline=THEME["sky"], width=2)
        name = (v_child_name.get() or "B").strip()
        avatar_initial_id[0] = avatar_canvas.create_text(
            19, 19, text=name[0].upper(), fill=THEME["sky_dark"], font=("Segoe UI", 13, "bold")
        )

    _draw_avatar()

    lbl_greeting = tk.Label(
        header,
        text=f"Chào {v_child_name.get()}!",
        bg=THEME["card"],
        fg=THEME["ink"],
        font=("Segoe UI", 14, "bold"),
    )
    lbl_greeting.pack(side=tk.LEFT)

    def _toggle_view() -> None:
        if state["view"] == "child":
            state["view"] = "settings"
            child_scroll_wrap.pack_forget()
            settings_frame.pack(fill=tk.BOTH, expand=True, padx=14, pady=10)
            btn_nav.configure(text="← Góc của Bé")
        else:
            state["view"] = "child"
            settings_frame.pack_forget()
            child_scroll_wrap.pack(fill=tk.BOTH, expand=True)
            btn_nav.configure(text="Cài đặt")
            lbl_greeting.configure(text=f"Chào {v_child_name.get().strip() or 'Bé'}!")
            _draw_avatar()

    btn_nav = _btn(header, "Cài đặt", _toggle_view, bg=THEME["slate_btn"], active_bg="#0F172A", font_size=9, pady=6, padx=12)
    btn_nav.pack(side=tk.RIGHT)

    badge_lbl = tk.Label(
        header,
        text="Đang kiểm tra...",
        bg=THEME["bg_amber"],
        fg=THEME["amber_dark"],
        font=("Segoe UI", 8, "bold"),
        padx=10,
        pady=4,
    )
    badge_lbl.pack(side=tk.RIGHT, padx=(0, 8))

    # ================================================================
    # VIEW 1: CHILD VIEW (matches dashboard/src/components/ChildView.jsx)
    # ================================================================
    child_scroll_wrap = tk.Frame(root, bg=THEME["bg_sky_soft"])
    child_scroll_wrap.pack(fill=tk.BOTH, expand=True)

    cv = tk.Canvas(child_scroll_wrap, bg=THEME["bg_sky_soft"], highlightthickness=0)
    scrollbar = tk.Scrollbar(child_scroll_wrap, orient=tk.VERTICAL, command=cv.yview)
    child_inner = tk.Frame(cv, bg=THEME["bg_sky_soft"], padx=18, pady=16)

    child_window = cv.create_window((0, 0), window=child_inner, anchor="nw")
    cv.configure(yscrollcommand=scrollbar.set)
    cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    child_inner.bind("<Configure>", lambda _e: cv.configure(scrollregion=cv.bbox("all")))
    cv.bind("<Configure>", lambda e: cv.itemconfigure(child_window, width=e.width))

    # --- Hero Guardy Card ---
    hero = _card(child_inner, bg=THEME["card"], border=THEME["border_amber"], padx=20, pady=18)
    hero.pack(fill=tk.X, pady=(0, 14))

    mascot_canvas = tk.Canvas(hero, width=120, height=118, bg=THEME["card"], highlightthickness=0)
    mascot_canvas.pack(pady=(0, 4))
    _draw_guardy(mascot_canvas, "celebrate")

    lbl_hero_title = tk.Label(
        hero,
        text="Sẵn sàng cùng Guardy!",
        bg=THEME["card"],
        fg=THEME["ink"],
        font=("Segoe UI", 19, "bold"),
        wraplength=440,
        justify=tk.CENTER,
    )
    lbl_hero_title.pack(pady=(2, 2))

    lbl_hero_sub = tk.Label(
        hero,
        text="Đã dùng 0 / 0 phút · Nhấn Bắt đầu để đồng bộ cùng Bố/Mẹ",
        bg=THEME["card"],
        fg=THEME["ink_muted"],
        font=("Segoe UI", 9, "bold"),
        wraplength=440,
        justify=tk.CENTER,
    )
    lbl_hero_sub.pack(pady=(0, 10))

    # Colorful rounded-feel progress bar (emerald -> sky -> amber)
    progress_canvas = tk.Canvas(hero, height=20, bg=THEME["card"], highlightthickness=0)
    progress_canvas.pack(fill=tk.X, pady=(0, 10))

    def _draw_progress(pct: int) -> None:
        progress_canvas.delete("all")
        w = max(progress_canvas.winfo_width(), 380)
        progress_canvas.create_rectangle(0, 2, w, 18, fill=THEME["bg_amber"], outline=THEME["border_amber"], width=1)
        fill_w = int((max(0, min(100, pct)) / 100) * (w - 4))
        if fill_w > 0:
            # 3-stop storybook gradient simulation
            seg1 = min(fill_w, int((w - 4) * 0.45))
            seg2 = max(0, min(fill_w - seg1, int((w - 4) * 0.35)))
            seg3 = max(0, fill_w - seg1 - seg2)
            if seg1 > 0:
                progress_canvas.create_rectangle(2, 4, 2 + seg1, 16, fill="#34D399", outline="")
            if seg2 > 0:
                progress_canvas.create_rectangle(2 + seg1, 4, 2 + seg1 + seg2, 16, fill="#38BDF8", outline="")
            if seg3 > 0:
                progress_canvas.create_rectangle(2 + seg1 + seg2, 4, 2 + seg1 + seg2 + seg3, 16, fill="#FBBF24", outline="")

    # Compact Start / Stop pill directly inside Hero Card for 1-click VM launch
    def _on_toggle_agent() -> None:
        if worker.is_running:
            _append_log("Đang gửi lệnh dừng Agent...")
            worker.stop()
            btn_start.configure(state=tk.DISABLED, text="Đang dừng...")
            return

        if not state["paired"]:
            messagebox.showinfo(
                "Chưa ghép đôi",
                "Nhờ Bố/Mẹ mở mục 'Cài đặt' ở góc trên phải để ghép đôi máy tính trước nhé!",
                parent=root,
            )
            if state["view"] != "settings":
                _toggle_view()
            return

        cur = _collect_settings()
        try:
            cur.to_agent_config(base_config=base_config).validate_for_operation()
        except ValueError as exc:
            messagebox.showwarning("Thiếu cấu hình bảo mật", str(exc), parent=root)
            if state["view"] != "settings":
                _toggle_view()
            return

        save_gui_settings(cur)
        btn_start.configure(text="Dừng bảo vệ", bg=THEME["rose"], activebackground=THEME["rose_dark"])
        _refresh_badge()
        worker.start(cur, base_config)

    btn_start = _btn(
        hero,
        "▶  Bắt đầu bảo vệ",
        _on_toggle_agent,
        bg=THEME["emerald"],
        active_bg=THEME["emerald_dark"],
        font_size=10,
        pady=8,
    )
    btn_start.pack()

    # --- "Xin Bố/Mẹ" Card (exact match to ChildView.jsx) ---
    ask_card = _card(child_inner, bg=THEME["card"], border=THEME["border_sky"], padx=18, pady=16)
    ask_card.pack(fill=tk.X, pady=(0, 12))

    tk.Label(
        ask_card,
        text="✨  Xin Bố/Mẹ",
        bg=THEME["card"],
        fg=THEME["ink"],
        font=("Segoe UI", 12, "bold"),
    ).pack(anchor="w", pady=(0, 10))

    # 2 big toggle buttons: Thêm giờ | Mở trang web
    type_row = tk.Frame(ask_card, bg=THEME["card"])
    type_row.pack(fill=tk.X, pady=(0, 10))

    chips_frame = tk.Frame(ask_card, bg=THEME["card"])
    chips_frame.pack(fill=tk.X, pady=(0, 6))

    domain_entry_wrap = tk.Frame(ask_card, bg=THEME["card"])
    tk.Entry(
        domain_entry_wrap,
        textvariable=v_req_value,
        font=("Segoe UI", 10, "bold"),
        bg=THEME["bg_cream"],
        fg=THEME["ink"],
        relief=tk.SOLID,
        bd=1,
    ).pack(fill=tk.X, ipady=5)

    def _render_value_chips() -> None:
        for child in chips_frame.winfo_children():
            child.destroy()
        items = EXTRA_TIME_CHIPS if state["req_type"] == "extra_time" else DOMAIN_CHIPS
        for val in items:
            active = v_req_value.get() == val
            b = tk.Button(
                chips_frame,
                text=val,
                command=lambda v=val: (v_req_value.set(v), _render_value_chips()),
                bg=THEME["sky"] if active else THEME["bg_amber"],
                fg="#FFFFFF" if active else THEME["ink"],
                activebackground=THEME["sky_dark"],
                activeforeground="#FFFFFF",
                relief=tk.FLAT,
                bd=0,
                cursor="hand2",
                font=("Segoe UI", 9, "bold"),
                padx=11,
                pady=5,
            )
            b.pack(side=tk.LEFT, padx=(0, 6), pady=2)
        if state["req_type"] == "false_positive":
            domain_entry_wrap.pack(fill=tk.X, pady=(0, 8), after=chips_frame)
        else:
            domain_entry_wrap.pack_forget()

    def _select_req_type(rtype: str) -> None:
        state["req_type"] = rtype
        if rtype == "extra_time":
            v_req_value.set(EXTRA_TIME_CHIPS[0])
            btn_type_time.configure(bg=THEME["bg_sky"], fg=THEME["sky_dark"], highlightbackground=THEME["sky"])
            btn_type_web.configure(bg="#F8FAFC", fg=THEME["ink_muted"], highlightbackground="#E2E8F0")
        else:
            v_req_value.set(DOMAIN_CHIPS[0])
            btn_type_web.configure(bg=THEME["bg_amber"], fg=THEME["amber_dark"], highlightbackground=THEME["amber"])
            btn_type_time.configure(bg="#F8FAFC", fg=THEME["ink_muted"], highlightbackground="#E2E8F0")
        _render_value_chips()

    btn_type_time = tk.Button(
        type_row,
        text="⏰  Thêm giờ",
        command=lambda: _select_req_type("extra_time"),
        bg=THEME["bg_sky"],
        fg=THEME["sky_dark"],
        relief=tk.FLAT,
        highlightbackground=THEME["sky"],
        highlightthickness=2,
        cursor="hand2",
        font=("Segoe UI", 10, "bold"),
        pady=9,
    )
    btn_type_time.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))

    btn_type_web = tk.Button(
        type_row,
        text="🌐  Mở trang web",
        command=lambda: _select_req_type("false_positive"),
        bg="#F8FAFC",
        fg=THEME["ink_muted"],
        relief=tk.FLAT,
        highlightbackground="#E2E8F0",
        highlightthickness=2,
        cursor="hand2",
        font=("Segoe UI", 10, "bold"),
        pady=9,
    )
    btn_type_web.pack(side=tk.LEFT, fill=tk.X, expand=True)

    _render_value_chips()

    # Reason quick-pick chips
    reason_chips_frame = tk.Frame(ask_card, bg=THEME["card"])
    reason_chips_frame.pack(fill=tk.X, pady=(6, 6))

    def _render_reason_chips() -> None:
        for child in reason_chips_frame.winfo_children():
            child.destroy()
        for idx, text in enumerate(REASON_CHIPS):
            active = v_req_reason.get() == text
            b = tk.Button(
                reason_chips_frame,
                text=text,
                command=lambda t=text: (v_req_reason.set(t), _render_reason_chips()),
                bg=THEME["emerald"] if active else "#F8FAFC",
                fg="#FFFFFF" if active else THEME["ink_muted"],
                activebackground=THEME["emerald_dark"],
                activeforeground="#FFFFFF",
                relief=tk.FLAT,
                cursor="hand2",
                font=("Segoe UI", 8, "bold"),
                padx=8,
                pady=4,
            )
            b.pack(anchor="w", pady=2)

    _render_reason_chips()

    tk.Label(
        ask_card,
        text="Viết lời nhắn gửi Bố/Mẹ:",
        bg=THEME["card"],
        fg=THEME["ink_subtle"],
        font=("Segoe UI", 8, "bold"),
    ).pack(anchor="w", pady=(4, 2))
    tk.Entry(
        ask_card,
        textvariable=v_req_reason,
        font=("Segoe UI", 10),
        bg=THEME["bg_cream"],
        fg=THEME["ink"],
        relief=tk.SOLID,
        bd=1,
    ).pack(fill=tk.X, ipady=6, pady=(0, 10))

    lbl_feedback = tk.Label(
        ask_card,
        text="",
        bg=THEME["card"],
        fg=THEME["emerald_dark"],
        font=("Segoe UI", 9, "bold"),
        wraplength=420,
        justify=tk.LEFT,
    )

    sent_list_frame = tk.Frame(ask_card, bg=THEME["card"])

    def _render_sent_requests() -> None:
        for child in sent_list_frame.winfo_children():
            child.destroy()
        recent: List[Dict[str, str]] = state["sent_requests"][:3]
        if not recent:
            sent_list_frame.pack_forget()
            return
        sent_list_frame.pack(fill=tk.X, pady=(8, 0))
        for item in recent:
            row = tk.Frame(
                sent_list_frame,
                bg=THEME["bg_cream"],
                highlightbackground=THEME["border_amber"],
                highlightthickness=1,
                padx=10,
                pady=6,
            )
            row.pack(fill=tk.X, pady=2)
            tk.Label(
                row,
                text=f"{item['value']}: “{item['reason']}”",
                bg=THEME["bg_cream"],
                fg=THEME["ink"],
                font=("Segoe UI", 8, "bold"),
                anchor="w",
            ).pack(side=tk.LEFT, fill=tk.X, expand=True)
            tk.Label(
                row,
                text=format_request_status_label(item["status"]),
                bg=THEME["bg_amber"],
                fg=THEME["amber_dark"],
                font=("Segoe UI", 8, "bold"),
                padx=8,
                pady=2,
            ).pack(side=tk.RIGHT)

    def _show_feedback(kind: str, text: str) -> None:
        if kind == "success":
            lbl_feedback.configure(bg=THEME["bg_emerald_soft"], fg=THEME["emerald_dark"], text=f"✓  {text}", padx=10, pady=6)
        else:
            lbl_feedback.configure(bg=THEME["bg_rose"], fg=THEME["rose_dark"], text=f"!  {text}", padx=10, pady=6)
        lbl_feedback.pack(fill=tk.X, pady=(8, 0))

    def _on_send_request() -> None:
        val = v_req_value.get().strip()
        rsn = v_req_reason.get().strip()
        if len(rsn) < 3 or not val:
            _show_feedback("error", "Bé chọn mục và viết ít nhất 3 ký tự lời nhắn cho Bố/Mẹ nhé!")
            return
        if not worker.is_running:
            _show_feedback("error", "Nhờ Bố/Mẹ bấm 'Bắt đầu bảo vệ' để gửi lời nhắn nha!")
            return
        if worker.submit_request(state["req_type"], val, rsn):
            state["sent_requests"].insert(0, {"value": val, "reason": rsn, "status": "pending"})
            v_req_reason.set("")
            _render_reason_chips()
            _render_sent_requests()
            _show_feedback("success", "Đã gửi lời nhắn tới Bố/Mẹ rồi nhé!")
            _append_log(f"Đã gửi yêu cầu ({state['req_type']}): {val}")
        else:
            _show_feedback("error", "Guardy đang kết nối tới máy chủ, thử lại sau vài giây nhé!")

    _btn(
        ask_card,
        "✉  Gửi ngay",
        _on_send_request,
        bg=THEME["sky"],
        active_bg=THEME["sky_dark"],
        font_size=10,
        pady=9,
    ).pack(fill=tk.X)

    # --- Collapsible "Xem lịch sử" & Minh bạch (matches ChildView.jsx) ---
    history_card = _card(child_inner, bg=THEME["card"], border=THEME["border_amber"], padx=14, pady=12)

    tk.Label(
        history_card,
        text="🛡  Guardy ghi nhận gì về em?",
        bg=THEME["card"],
        fg=THEME["emerald_dark"],
        font=("Segoe UI", 10, "bold"),
    ).pack(anchor="w", pady=(0, 4))
    tk.Label(
        history_card,
        text=PRIVACY_SUMMARY_TEXT,
        bg=THEME["bg_emerald_soft"],
        fg=THEME["ink"],
        font=("Segoe UI", 8),
        justify=tk.LEFT,
        padx=10,
        pady=8,
    ).pack(fill=tk.X, pady=(0, 8))

    tk.Label(
        history_card,
        text="Nhật ký trạng thái an toàn:",
        bg=THEME["card"],
        fg=THEME["ink_subtle"],
        font=("Segoe UI", 8, "bold"),
    ).pack(anchor="w", pady=(0, 2))
    log_box = scrolledtext.ScrolledText(
        history_card,
        height=6,
        font=("Consolas", 8),
        bg=THEME["bg_cream"],
        fg=THEME["ink"],
        relief=tk.FLAT,
        state=tk.DISABLED,
        wrap=tk.WORD,
    )
    log_box.pack(fill=tk.BOTH, expand=True)

    def _append_log(msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        safe = _sanitize_log(msg)
        log_box.configure(state=tk.NORMAL)
        log_box.insert(tk.END, f"[{ts}] {safe}\n")
        line_count = int(log_box.index("end-1c").split(".")[0])
        if line_count > MAX_LOG_LINES:
            log_box.delete("1.0", f"{line_count - MAX_LOG_LINES}.0")
        log_box.see(tk.END)
        log_box.configure(state=tk.DISABLED)

    def _toggle_history() -> None:
        state["show_history"] = not state["show_history"]
        if state["show_history"]:
            history_card.pack(fill=tk.X, pady=(8, 4))
            btn_history.configure(text="Ẩn lịch sử  ▲")
        else:
            history_card.pack_forget()
            btn_history.configure(text="Xem lịch sử  ▼")

    btn_history = tk.Button(
        child_inner,
        text="Xem lịch sử  ▼",
        command=_toggle_history,
        bg=THEME["card"],
        fg=THEME["ink_muted"],
        activebackground=THEME["bg_amber_soft"],
        relief=tk.FLAT,
        highlightbackground=THEME["border_amber"],
        highlightthickness=1,
        cursor="hand2",
        font=("Segoe UI", 9, "bold"),
        padx=18,
        pady=7,
    )
    btn_history.pack(pady=(2, 6))

    # ================================================================
    # VIEW 2: SETTINGS & PAIRING (for Parent / VM setup)
    # ================================================================
    settings_frame = tk.Frame(root, bg=THEME["bg_sky_soft"])

    conn_card = _card(settings_frame, padx=14, pady=12)
    conn_card.pack(fill=tk.X, pady=(0, 10))
    tk.Label(conn_card, text="1. Kết nối Backend & Tùy chọn bảo vệ", bg=THEME["card"], fg=THEME["ink"], font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))

    tk.Label(conn_card, text="Tên hiển thị của bé:", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w")
    tk.Entry(conn_card, textvariable=v_child_name, font=("Segoe UI", 9)).grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=2)

    tk.Label(conn_card, text="Backend URL:", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w")
    tk.Entry(conn_card, textvariable=v_backend, font=("Segoe UI", 9)).grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=2)

    tk.Label(conn_card, text="Môi trường:", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=3, column=0, sticky="w")
    env_row = tk.Frame(conn_card, bg=THEME["card"])
    env_row.grid(row=3, column=1, sticky="w", padx=(8, 0), pady=2)
    tk.Radiobutton(env_row, text="development", variable=v_env, value=ENV_DEVELOPMENT, bg=THEME["card"]).pack(side=tk.LEFT)
    tk.Radiobutton(env_row, text="production", variable=v_env, value=ENV_PRODUCTION, bg=THEME["card"]).pack(side=tk.LEFT, padx=(8, 0))

    tk.Checkbutton(conn_card, text="Cho phép checksum-only (CHỈ khi development)", variable=v_allow_dev, bg=THEME["card"], fg=THEME["ink"], font=("Segoe UI", 9)).grid(row=4, column=0, columnspan=2, sticky="w")

    tk.Label(conn_card, text="Ed25519 Public Key:", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=5, column=0, sticky="nw")
    txt_pubkey = tk.Text(conn_card, height=3, font=("Consolas", 8), bg=THEME["bg_cream"])
    txt_pubkey.grid(row=5, column=1, sticky="ew", padx=(8, 0), pady=2)
    if settings.ed25519_public_key_pem:
        txt_pubkey.insert("1.0", settings.ed25519_public_key_pem)

    tk.Label(conn_card, text="Key ID (tùy chọn):", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=6, column=0, sticky="w")
    tk.Entry(conn_card, textvariable=v_key_id, font=("Segoe UI", 9)).grid(row=6, column=1, sticky="ew", padx=(8, 0), pady=2)

    tog = tk.Frame(conn_card, bg=THEME["card"])
    tog.grid(row=7, column=0, columnspan=2, sticky="w", pady=(6, 0))
    tk.Checkbutton(tog, text="Chặn app (--enforce)", variable=v_enforce, bg=THEME["card"], font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w", padx=(0, 12))
    tk.Checkbutton(tog, text="Lọc DNS cục bộ", variable=v_dns, bg=THEME["card"], font=("Segoe UI", 9)).grid(row=0, column=1, sticky="w")
    tk.Checkbutton(tog, text="Đổi DNS Windows (Admin)", variable=v_sys_dns, bg=THEME["card"], font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w", padx=(0, 12))
    tk.Checkbutton(tog, text="Icon khay hệ thống", variable=v_tray, bg=THEME["card"], font=("Segoe UI", 9)).grid(row=1, column=1, sticky="w")

    net_row = tk.Frame(conn_card, bg=THEME["card"])
    net_row.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(6, 0))
    tk.Label(net_row, text="Adapter:", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).pack(side=tk.LEFT)
    tk.Entry(net_row, textvariable=v_iface, width=11, font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(4, 8))
    tk.Label(net_row, text="Port:", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).pack(side=tk.LEFT)
    tk.Entry(net_row, textvariable=v_dns_port, width=5, font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(4, 8))
    tk.Label(net_row, text="Upstream:", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).pack(side=tk.LEFT)
    tk.Entry(net_row, textvariable=v_upstream, width=9, font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(4, 0))

    cbtns = tk.Frame(conn_card, bg=THEME["card"])
    cbtns.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(10, 0))

    def _on_save_settings() -> None:
        cur = _collect_settings()
        save_gui_settings(cur)
        lbl_greeting.configure(text=f"Chào {cur.child_display_name}!")
        _draw_avatar()
        messagebox.showinfo("Đã lưu", "Cài đặt đã được lưu (không chứa token bí mật).", parent=root)

    def _on_check_health() -> None:
        url = v_backend.get().strip()
        btn_health.configure(state=tk.DISABLED, text="Đang kiểm tra...")
        threading.Thread(target=lambda: _enqueue("health", check_backend_health(url)), daemon=True).start()

    _btn(cbtns, "Lưu cài đặt", _on_save_settings, bg=THEME["sky"], active_bg=THEME["sky_dark"], font_size=9, pady=6).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
    btn_health = _btn(cbtns, "Kiểm tra kết nối", _on_check_health, bg=THEME["slate_btn"], active_bg="#0F172A", font_size=9, pady=6)
    btn_health.pack(side=tk.LEFT, fill=tk.X, expand=True)
    conn_card.columnconfigure(1, weight=1)

    # Pairing Card
    pair_card = _card(settings_frame, bg=THEME["bg_cream_soft"], border=THEME["border_amber"], padx=14, pady=12)
    pair_card.pack(fill=tk.X)
    tk.Label(pair_card, text="2. Ghép đôi thiết bị (làm 1 lần)", bg=THEME["bg_cream_soft"], fg=THEME["ink"], font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
    tk.Label(pair_card, text="Child ID:", bg=THEME["bg_cream_soft"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w")
    tk.Entry(pair_card, textvariable=v_child_id, font=("Consolas", 9)).grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=2)
    tk.Label(pair_card, text="Mã 8 ký tự:", bg=THEME["bg_cream_soft"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w")
    tk.Entry(pair_card, textvariable=v_pair_code, font=("Consolas", 11, "bold")).grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=2)
    tk.Label(pair_card, text="Tên máy tính:", bg=THEME["bg_cream_soft"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=3, column=0, sticky="w")
    tk.Entry(pair_card, textvariable=v_device_name, font=("Segoe UI", 9)).grid(row=3, column=1, sticky="ew", padx=(8, 0), pady=2)

    lbl_pair_info = tk.Label(pair_card, text="Trạng thái: chưa kiểm tra", bg=THEME["bg_cream_soft"], fg=THEME["ink_muted"], font=("Segoe UI", 9))
    lbl_pair_info.grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 6))

    pbtns = tk.Frame(pair_card, bg=THEME["bg_cream_soft"])
    pbtns.grid(row=5, column=0, columnspan=2, sticky="ew")

    def _on_pair() -> None:
        ok, err, cid, code, name = validate_pair_inputs(v_child_id.get(), v_pair_code.get(), v_device_name.get())
        if not ok:
            messagebox.showwarning("Thiếu thông tin ghép đôi", err, parent=root)
            return
        v_pair_code.set(code)
        cur = _collect_settings()
        save_gui_settings(cur)
        btn_pair.configure(state=tk.DISABLED, text="Đang ghép đôi...")

        def _work() -> None:
            async def _do() -> Any:
                cfg = cur.to_agent_config(child_id=cid, pairing_code=code, device_name=name, base_config=base_config)
                client = HTTPClient(
                    base_url=cfg.backend_base_url,
                    timeout=cfg.http_timeout_seconds,
                    agent_version=cfg.agent_version,
                    tls_pins_sha256=cfg.tls_pins_sha256,
                    env=cfg.env,
                )

                async def _refresh() -> Optional[str]:
                    res = await refresh_device_tokens(client)
                    return res.device_token if res.success else None

                client.set_refresh_callback(_refresh)
                return await verify_pairing_code(client, cfg)

            _enqueue("pair_result", asyncio.run(_do()))

        threading.Thread(target=_work, daemon=True).start()

    def _on_clear_pair() -> None:
        if worker.is_running:
            messagebox.showwarning("Agent đang chạy", "Vui lòng dừng Agent trước khi xóa ghép đôi.", parent=root)
            return
        if not messagebox.askyesno("Xác nhận", "Xóa thông tin ghép đôi trên máy này?", parent=root):
            return
        asyncio.run(clear_pairing(_collect_settings().to_agent_config(base_config=base_config)))
        state["paired"] = False
        _refresh_pair_info()
        _refresh_badge()

    btn_pair = _btn(pbtns, "Ghép đôi thiết bị", _on_pair, bg=THEME["emerald"], active_bg=THEME["emerald_dark"], font_size=9, pady=7)
    btn_pair.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
    _btn(pbtns, "Xóa ghép đôi", _on_clear_pair, bg=THEME["rose"], active_bg=THEME["rose_dark"], font_size=9, pady=7).pack(side=tk.LEFT)
    pair_card.columnconfigure(1, weight=1)

    # ---------------- Sync loop ----------------
    def _refresh_badge() -> None:
        label, bg, fg = format_status_badge(state["snapshot"], running=worker.is_running, paired=state["paired"])
        badge_lbl.configure(text=label, bg=bg, fg=fg)

    def _refresh_pair_info() -> None:
        if state["paired"]:
            lbl_pair_info.configure(
                text=f"Đã ghép đôi · Device: {load_device_id() or '?'} · Child: {load_child_id() or '?'}",
                fg=THEME["emerald_dark"],
            )
        else:
            lbl_pair_info.configure(
                text="Chưa ghép đôi · Lấy Child ID & mã 8 ký tự từ Dashboard",
                fg=THEME["amber_dark"],
            )

    def _apply_snapshot(snap: TrayStatusSnapshot) -> None:
        state["snapshot"] = snap
        state["paired"] = snap.paired or state["paired"]
        mood = pick_mascot_mood(snap)
        _draw_guardy(mascot_canvas, mood)
        pct = compute_progress_pct(snap.used_minutes, snap.quota_minutes)
        _draw_progress(pct)

        if snap.is_locked or snap.state == "paused" or snap.paused_until is not None:
            hero.configure(bg=THEME["bg_indigo_soft"], highlightbackground=THEME["border_indigo"])
            mascot_canvas.configure(bg=THEME["bg_indigo_soft"])
            progress_canvas.configure(bg=THEME["bg_indigo_soft"])
            lbl_hero_title.configure(text="Đến giờ nghỉ mắt rồi 🌙", bg=THEME["bg_indigo_soft"], fg=THEME["ink_indigo"])
            msg = (
                f"💌 Bố/Mẹ nhắn: “{snap.lock_message}”"
                if snap.is_locked and snap.lock_message
                else "Bé uống nước và cho mắt nghỉ ngơi một lát nhé!"
            )
            lbl_hero_sub.configure(text=msg, bg=THEME["bg_indigo_soft"], fg=THEME["ink_muted"])
        else:
            hero.configure(bg=THEME["card"], highlightbackground=THEME["border_amber"])
            mascot_canvas.configure(bg=THEME["card"])
            progress_canvas.configure(bg=THEME["card"])
            if snap.quota_minutes > 0:
                lbl_hero_title.configure(
                    text=f"Bé còn {snap.remaining_minutes} phút hôm nay!",
                    bg=THEME["card"],
                    fg=THEME["emerald_dark"] if snap.remaining_minutes > 10 else THEME["amber_dark"],
                )
            else:
                lbl_hero_title.configure(text="Đang đồng bộ hạn mức...", bg=THEME["card"], fg=THEME["ink"])
            online_txt = "Trực tuyến" if snap.online else "Ngoại tuyến"
            pol = f" · {snap.policy_name}" if snap.policy_name else ""
            lbl_hero_sub.configure(
                text=f"Đã dùng {snap.used_minutes} / {snap.quota_minutes} phút · {online_txt}{pol}",
                bg=THEME["card"],
                fg=THEME["ink_muted"],
            )
        _refresh_badge()

    def _drain_queue() -> None:
        while True:
            try:
                kind, payload = ui_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                _append_log(str(payload))
            elif kind == "snapshot":
                _apply_snapshot(payload)
            elif kind == "stopped":
                btn_start.configure(
                    state=tk.NORMAL,
                    text="▶  Bắt đầu bảo vệ",
                    bg=THEME["emerald"],
                    activebackground=THEME["emerald_dark"],
                )
                _refresh_badge()
            elif kind == "health":
                ok, msg = payload
                btn_health.configure(state=tk.NORMAL, text="Kiểm tra kết nối")
                _append_log(msg)
                if ok:
                    messagebox.showinfo("Kết nối thành công", msg, parent=root)
                else:
                    messagebox.showerror("Lỗi kết nối", msg, parent=root)
            elif kind == "pair_result":
                btn_pair.configure(state=tk.NORMAL, text="Ghép đôi thiết bị")
                if payload.success:
                    state["paired"] = True
                    v_pair_code.set("")
                    _refresh_pair_info()
                    _refresh_badge()
                    _append_log(f"Ghép đôi thành công! Device ID: {payload.device_id}")
                    messagebox.showinfo(
                        "Ghép đôi thành công",
                        f"Device ID: {payload.device_id}\nToken đã lưu an toàn trong Windows DPAPI.",
                        parent=root,
                    )
                    if state["view"] == "settings":
                        _toggle_view()
                else:
                    _append_log(f"Ghép đôi thất bại: {payload.error}")
                    messagebox.showerror("Ghép đôi thất bại", str(payload.error), parent=root)
            elif kind == "init_paired":
                state["paired"] = bool(payload)
                _refresh_pair_info()
                _refresh_badge()
        root.after(UI_QUEUE_POLL_MS, _drain_queue)

    def _on_close() -> None:
        if worker.is_running:
            worker.stop()
            root.after(600, root.destroy)
        else:
            root.destroy()

    root.protocol("WM_DELETE_WINDOW", _on_close)

    threading.Thread(
        target=lambda: _enqueue("init_paired", asyncio.run(check_pairing_status(settings.to_agent_config(base_config=base_config)))),
        daemon=True,
    ).start()
    _draw_progress(0)
    root.after(UI_QUEUE_POLL_MS, _drain_queue)
    root.mainloop()
    return 0

