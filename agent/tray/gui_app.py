"""Desktop GUI companion app for OpenGuard Kids Windows Agent.

Mirrors the warm storybook palette of the React Dashboard (cream #FFFDF7,
sky #E0F2FE/#0EA5E9, amber #FEF3C7/#F59E0B, emerald #10B981, rose #F43F5E)
using Python's built-in ``tkinter`` so zero extra packages are required on
Windows 10 IoT LTSC VMs.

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
from typing import Any, Callable, Dict, Optional, Tuple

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
from agent.tray.tray_app import (
    PRIVACY_SUMMARY_TEXT,
    TrayStatusSnapshot,
    prompt_request_reason,
)

logger = get_logger("gui_app")

# Web Dashboard storybook color tokens (see dashboard/tailwind.config.js & index.css)
THEME: Dict[str, str] = {
    "bg_cream": "#FFFDF7",
    "bg_cream_soft": "#FFF9E6",
    "bg_sky": "#E0F2FE",
    "border_sky": "#7DD3FC",
    "bg_amber": "#FEF3C7",
    "border_amber": "#FDE68A",
    "bg_emerald": "#D1FAE5",
    "bg_rose": "#FFE4E6",
    "card": "#FFFFFF",
    "ink": "#1E293B",
    "ink_muted": "#475569",
    "ink_subtle": "#64748B",
    "sky": "#0EA5E9",
    "sky_dark": "#0369A1",
    "emerald": "#10B981",
    "emerald_dark": "#047857",
    "amber": "#F59E0B",
    "amber_dark": "#B45309",
    "rose": "#F43F5E",
    "rose_dark": "#BE123C",
    "slate_btn": "#E2E8F0",
    "track": "#FEF3C7",
}

PAIRING_CODE_RE = re.compile(r"^[A-Z0-9]{8}$")
MAX_LOG_LINES = 150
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
    """Validate and normalize pairing form inputs.

    Returns ``(ok, error_msg, norm_child_id, norm_code, norm_device_name)``.
    """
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
        return "Đang dừng", THEME["slate_btn"], THEME["ink"]
    if snapshot is not None and snapshot.is_locked:
        return "Đang khóa", THEME["bg_rose"], THEME["rose_dark"]
    if snapshot is not None and snapshot.state == "paused":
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


class _AgentWorker:
    """Runs ``agent.main.run_agent`` in a background daemon thread with its own event loop."""

    def __init__(
        self,
        *,
        on_event: Callable[[str, Any], None],
    ) -> None:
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
                    _log_cb(f"Agent dừng với mã lỗi {exit_code}. Kiểm tra tab Cài đặt.")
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
    """Launch the OpenGuard Kids storybook-styled desktop companion window."""
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, ttk

    base_config = initial_config or AgentConfig.from_env()
    settings = load_gui_settings(fallback_config=base_config)

    root = tk.Tk()
    root.title("OpenGuard Kids — Trợ lý máy tính")
    root.geometry("540x700")
    root.minsize(490, 620)
    root.configure(bg=THEME["bg_cream"])

    ui_queue: "queue.Queue[Tuple[str, Any]]" = queue.Queue()
    state: Dict[str, Any] = {
        "paired": False,
        "snapshot": None,
        "last_health": None,
    }

    def _enqueue(kind: str, payload: Any) -> None:
        ui_queue.put((kind, payload))

    worker = _AgentWorker(on_event=_enqueue)

    # Tkinter variables bound to Settings form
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
        )

    def _make_card(parent: tk.Widget, *, bg: str = THEME["card"], border: str = THEME["border_amber"], padx: int = 16, pady: int = 14) -> tk.Frame:
        return tk.Frame(
            parent,
            bg=bg,
            highlightbackground=border,
            highlightthickness=2,
            padx=padx,
            pady=pady,
        )

    def _make_toy_button(parent: tk.Widget, text: str, command: Callable[[], None], *, bg: str, fg: str = "#FFFFFF", active_bg: str = "", font_size: int = 10, pady: int = 8) -> tk.Button:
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
            padx=14,
            pady=pady,
        )

    def _draw_shield(canvas: tk.Canvas) -> None:
        canvas.create_oval(2, 2, 46, 46, fill=THEME["sky"], outline=THEME["sky_dark"], width=2)
        canvas.create_polygon(
            24, 10, 35, 15, 34, 28, 24, 38, 14, 28, 13, 15,
            fill="#FFFFFF", outline="#E0F2FE", width=1,
        )
        canvas.create_line(19, 24, 23, 28, 30, 19, fill=THEME["emerald"], width=3, capstyle=tk.ROUND, joinstyle=tk.ROUND)

    # ---------------- Header ----------------
    header = tk.Frame(root, bg=THEME["bg_cream"], padx=18, pady=12)
    header.pack(fill=tk.X)

    shield_canvas = tk.Canvas(header, width=48, height=48, bg=THEME["bg_cream"], highlightthickness=0)
    shield_canvas.pack(side=tk.LEFT, padx=(0, 12))
    _draw_shield(shield_canvas)

    title_box = tk.Frame(header, bg=THEME["bg_cream"])
    title_box.pack(side=tk.LEFT, fill=tk.X, expand=True)
    tk.Label(
        title_box,
        text="OpenGuard Kids",
        bg=THEME["bg_cream"],
        fg=THEME["ink"],
        font=("Segoe UI", 16, "bold"),
    ).pack(anchor="w")
    tk.Label(
        title_box,
        text="Trợ lý bảo vệ trên máy tính của bé",
        bg=THEME["bg_cream"],
        fg=THEME["ink_muted"],
        font=("Segoe UI", 9),
    ).pack(anchor="w")

    badge_lbl = tk.Label(
        header,
        text="Đang kiểm tra...",
        bg=THEME["bg_amber"],
        fg=THEME["amber_dark"],
        font=("Segoe UI", 9, "bold"),
        padx=12,
        pady=5,
    )
    badge_lbl.pack(side=tk.RIGHT)

    # ---------------- Notebook tabs styled warmly ----------------
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure("OGK.TNotebook", background=THEME["bg_cream"], borderwidth=0)
    style.configure(
        "OGK.TNotebook.Tab",
        background=THEME["bg_amber"],
        foreground=THEME["ink"],
        padding=(18, 8),
        font=("Segoe UI", 10, "bold"),
        borderwidth=0,
    )
    style.map(
        "OGK.TNotebook.Tab",
        background=[("selected", THEME["sky"])],
        foreground=[("selected", "#FFFFFF")],
    )

    notebook = ttk.Notebook(root, style="OGK.TNotebook")
    notebook.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 14))

    tab_home = tk.Frame(notebook, bg=THEME["bg_cream"], padx=4, pady=10)
    tab_setup = tk.Frame(notebook, bg=THEME["bg_cream"], padx=4, pady=10)
    notebook.add(tab_home, text="Tổng quan")
    notebook.add(tab_setup, text="Cài đặt & Ghép đôi")

    # ================================================================
    # TAB 1: TỔNG QUAN (Kid-friendly + 1-click controls)
    # ================================================================
    hero = _make_card(tab_home, bg=THEME["bg_sky"], border=THEME["border_sky"], padx=18, pady=16)
    hero.pack(fill=tk.X, pady=(0, 10))

    hero_top = tk.Frame(hero, bg=THEME["bg_sky"])
    hero_top.pack(fill=tk.X)
    tk.Label(
        hero_top,
        text="Thời gian còn lại hôm nay",
        bg=THEME["bg_sky"],
        fg=THEME["sky_dark"],
        font=("Segoe UI", 10, "bold"),
    ).pack(side=tk.LEFT)
    lbl_online = tk.Label(
        hero_top,
        text="● Chưa kết nối",
        bg=THEME["bg_sky"],
        fg=THEME["ink_subtle"],
        font=("Segoe UI", 9, "bold"),
    )
    lbl_online.pack(side=tk.RIGHT)

    lbl_remaining = tk.Label(
        hero,
        text="-- phút",
        bg=THEME["bg_sky"],
        fg=THEME["ink"],
        font=("Segoe UI", 28, "bold"),
    )
    lbl_remaining.pack(anchor="w", pady=(6, 4))

    progress_canvas = tk.Canvas(hero, height=14, bg=THEME["bg_sky"], highlightthickness=0)
    progress_canvas.pack(fill=tk.X, pady=(2, 6))

    lbl_usage_sub = tk.Label(
        hero,
        text="Đã dùng 0 / 0 phút · Bấm 'Bắt đầu bảo vệ' để đồng bộ chính sách",
        bg=THEME["bg_sky"],
        fg=THEME["ink_muted"],
        font=("Segoe UI", 9),
    )
    lbl_usage_sub.pack(anchor="w")

    def _draw_progress(pct: int, locked: bool = False) -> None:
        progress_canvas.delete("all")
        w = max(progress_canvas.winfo_width(), 400)
        progress_canvas.create_rectangle(0, 2, w, 12, fill=THEME["card"], outline=THEME["border_sky"], width=1)
        fill_w = int((max(0, min(100, pct)) / 100) * w)
        if fill_w > 0:
            color = THEME["rose"] if locked or pct >= 90 else THEME["emerald"] if pct < 70 else THEME["amber"]
            progress_canvas.create_rectangle(0, 2, fill_w, 12, fill=color, outline="")

    # Control Card
    ctrl_card = _make_card(tab_home)
    ctrl_card.pack(fill=tk.X, pady=(0, 10))
    tk.Label(
        ctrl_card,
        text="Điều khiển Agent",
        bg=THEME["card"],
        fg=THEME["ink"],
        font=("Segoe UI", 11, "bold"),
    ).pack(anchor="w", pady=(0, 6))

    toggles = tk.Frame(ctrl_card, bg=THEME["card"])
    toggles.pack(fill=tk.X, pady=(0, 10))
    tk.Checkbutton(
        toggles, text="Chặn app (--enforce)", variable=v_enforce,
        bg=THEME["card"], fg=THEME["ink"], selectcolor=THEME["bg_cream_soft"], font=("Segoe UI", 9),
    ).grid(row=0, column=0, sticky="w", padx=(0, 14))
    tk.Checkbutton(
        toggles, text="Lọc DNS cục bộ", variable=v_dns,
        bg=THEME["card"], fg=THEME["ink"], selectcolor=THEME["bg_cream_soft"], font=("Segoe UI", 9),
    ).grid(row=0, column=1, sticky="w")
    tk.Checkbutton(
        toggles, text="Đổi DNS Windows (Admin)", variable=v_sys_dns,
        bg=THEME["card"], fg=THEME["ink"], selectcolor=THEME["bg_cream_soft"], font=("Segoe UI", 9),
    ).grid(row=1, column=0, sticky="w", padx=(0, 14), pady=(4, 0))
    tk.Checkbutton(
        toggles, text="Hiện icon khay hệ thống", variable=v_tray,
        bg=THEME["card"], fg=THEME["ink"], selectcolor=THEME["bg_cream_soft"], font=("Segoe UI", 9),
    ).grid(row=1, column=1, sticky="w", pady=(4, 0))

    btn_row = tk.Frame(ctrl_card, bg=THEME["card"])
    btn_row.pack(fill=tk.X)

    def _on_toggle_agent() -> None:
        if worker.is_running:
            _append_log("Đang gửi lệnh dừng Agent...")
            worker.stop()
            btn_start.configure(state=tk.DISABLED, text="Đang dừng...")
            return

        if not state["paired"]:
            messagebox.showinfo(
                "Chưa ghép đôi",
                "Hãy mở tab 'Cài đặt & Ghép đôi' để ghép đôi thiết bị trước khi chạy Agent.",
                parent=root,
            )
            notebook.select(tab_setup)
            return

        cur = _collect_settings()
        try:
            cur.to_agent_config(base_config=base_config).validate_for_operation()
        except ValueError as exc:
            messagebox.showwarning("Thiếu cấu hình bảo mật", str(exc), parent=root)
            notebook.select(tab_setup)
            return

        save_gui_settings(cur)
        btn_start.configure(text="Dừng Agent", bg=THEME["rose"], activebackground=THEME["rose_dark"])
        _refresh_badge()
        worker.start(cur, base_config)

    btn_start = _make_toy_button(
        btn_row,
        "Bắt đầu bảo vệ",
        _on_toggle_agent,
        bg=THEME["emerald"],
        active_bg=THEME["emerald_dark"],
        font_size=11,
        pady=10,
    )
    btn_start.pack(fill=tk.X)

    # Kid Request Card (NT3 + NT6 transparency)
    kid_card = _make_card(tab_home, bg=THEME["bg_cream_soft"], border=THEME["border_amber"])
    kid_card.pack(fill=tk.X, pady=(0, 10))
    tk.Label(
        kid_card,
        text="Góc của bé & Minh bạch",
        bg=THEME["bg_cream_soft"],
        fg=THEME["ink"],
        font=("Segoe UI", 10, "bold"),
    ).pack(anchor="w", pady=(0, 8))

    kid_btns = tk.Frame(kid_card, bg=THEME["bg_cream_soft"])
    kid_btns.pack(fill=tk.X)

    def _handle_kid_request(req_type: str) -> None:
        if not worker.is_running:
            messagebox.showinfo(
                "Agent chưa chạy",
                "Hãy bấm 'Bắt đầu bảo vệ' để gửi yêu cầu tới phụ huynh.",
                parent=root,
            )
            return
        res = prompt_request_reason(req_type, headless=False)
        if not res:
            return
        value, reason = res
        if worker.submit_request(req_type, value, reason):
            _append_log(f"Đã gửi yêu cầu ({req_type}) tới phụ huynh.")
            messagebox.showinfo("Đã gửi", "Phụ huynh sẽ nhận được yêu cầu sớm nhất!", parent=root)
        else:
            messagebox.showwarning("Chưa sẵn sàng", "Agent chưa kết nối xong, vui lòng thử lại sau vài giây.", parent=root)

    def _show_privacy() -> None:
        messagebox.showinfo("Ứng dụng này ghi nhận gì?", PRIVACY_SUMMARY_TEXT, parent=root)

    _make_toy_button(
        kid_btns, "Xin thêm 15p", lambda: _handle_kid_request("extra_time"),
        bg=THEME["amber"], active_bg=THEME["amber_dark"], font_size=9, pady=7,
    ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
    _make_toy_button(
        kid_btns, "Báo chặn nhầm", lambda: _handle_kid_request("false_positive"),
        bg=THEME["sky"], active_bg=THEME["sky_dark"], font_size=9, pady=7,
    ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
    _make_toy_button(
        kid_btns, "Dữ liệu ghi nhận", _show_privacy,
        bg="#334155", active_bg="#0F172A", font_size=9, pady=7,
    ).pack(side=tk.LEFT, fill=tk.X, expand=True)

    # Log Card
    log_card = _make_card(tab_home, padx=12, pady=10)
    log_card.pack(fill=tk.BOTH, expand=True)
    tk.Label(
        log_card,
        text="Nhật ký hoạt động (chỉ trạng thái an toàn)",
        bg=THEME["card"],
        fg=THEME["ink_subtle"],
        font=("Segoe UI", 9, "bold"),
    ).pack(anchor="w", pady=(0, 4))

    log_box = scrolledtext.ScrolledText(
        log_card,
        height=7,
        font=("Consolas", 9),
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

    # ================================================================
    # TAB 2: CÀI ĐẶT & GHÉP ĐÔI
    # ================================================================
    conn_card = _make_card(tab_setup, padx=14, pady=12)
    conn_card.pack(fill=tk.X, pady=(0, 10))
    tk.Label(
        conn_card,
        text="1. Kết nối Backend & Bảo mật",
        bg=THEME["card"],
        fg=THEME["ink"],
        font=("Segoe UI", 10, "bold"),
    ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))

    tk.Label(conn_card, text="Backend URL:", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w")
    tk.Entry(conn_card, textvariable=v_backend, font=("Segoe UI", 9)).grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=2)

    tk.Label(conn_card, text="Môi trường:", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w")
    env_row = tk.Frame(conn_card, bg=THEME["card"])
    env_row.grid(row=2, column=1, sticky="w", padx=(8, 0), pady=2)
    tk.Radiobutton(env_row, text="development", variable=v_env, value=ENV_DEVELOPMENT, bg=THEME["card"]).pack(side=tk.LEFT)
    tk.Radiobutton(env_row, text="production", variable=v_env, value=ENV_PRODUCTION, bg=THEME["card"]).pack(side=tk.LEFT, padx=(8, 0))

    tk.Checkbutton(
        conn_card,
        text="Cho phép checksum-only (CHỈ khi development)",
        variable=v_allow_dev,
        bg=THEME["card"], fg=THEME["ink"], font=("Segoe UI", 9),
    ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(2, 2))

    tk.Label(conn_card, text="Ed25519 Public Key:", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=4, column=0, sticky="nw")
    txt_pubkey = tk.Text(conn_card, height=3, font=("Consolas", 8), bg=THEME["bg_cream"])
    txt_pubkey.grid(row=4, column=1, sticky="ew", padx=(8, 0), pady=2)
    if settings.ed25519_public_key_pem:
        txt_pubkey.insert("1.0", settings.ed25519_public_key_pem)

    tk.Label(conn_card, text="Key ID (tùy chọn):", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=5, column=0, sticky="w")
    tk.Entry(conn_card, textvariable=v_key_id, font=("Segoe UI", 9)).grid(row=5, column=1, sticky="ew", padx=(8, 0), pady=2)

    net_row = tk.Frame(conn_card, bg=THEME["card"])
    net_row.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(6, 0))
    tk.Label(net_row, text="Adapter:", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).pack(side=tk.LEFT)
    tk.Entry(net_row, textvariable=v_iface, width=12, font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(4, 10))
    tk.Label(net_row, text="DNS Port:", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).pack(side=tk.LEFT)
    tk.Entry(net_row, textvariable=v_dns_port, width=5, font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(4, 10))
    tk.Label(net_row, text="Upstream:", bg=THEME["card"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).pack(side=tk.LEFT)
    tk.Entry(net_row, textvariable=v_upstream, width=10, font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(4, 0))

    conn_btns = tk.Frame(conn_card, bg=THEME["card"])
    conn_btns.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(10, 0))

    def _on_save_settings() -> None:
        cur = _collect_settings()
        path = save_gui_settings(cur)
        _append_log(f"Đã lưu cài đặt vào {path}")
        messagebox.showinfo("Đã lưu", "Cài đặt đã được lưu (không chứa token bí mật).", parent=root)

    def _on_check_health() -> None:
        url = v_backend.get().strip()
        btn_health.configure(state=tk.DISABLED, text="Đang kiểm tra...")

        def _work() -> None:
            ok, msg = check_backend_health(url)
            _enqueue("health", (ok, msg))

        threading.Thread(target=_work, daemon=True).start()

    _make_toy_button(conn_btns, "Lưu cài đặt", _on_save_settings, bg=THEME["sky"], active_bg=THEME["sky_dark"], font_size=9, pady=6).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
    btn_health = _make_toy_button(conn_btns, "Kiểm tra kết nối", _on_check_health, bg="#334155", active_bg="#0F172A", font_size=9, pady=6)
    btn_health.pack(side=tk.LEFT, fill=tk.X, expand=True)

    conn_card.columnconfigure(1, weight=1)

    # Pairing Card
    pair_card = _make_card(tab_setup, bg=THEME["bg_cream_soft"], border=THEME["border_amber"], padx=14, pady=12)
    pair_card.pack(fill=tk.X)
    tk.Label(
        pair_card,
        text="2. Ghép đôi thiết bị (làm 1 lần)",
        bg=THEME["bg_cream_soft"],
        fg=THEME["ink"],
        font=("Segoe UI", 10, "bold"),
    ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))

    tk.Label(pair_card, text="Child ID:", bg=THEME["bg_cream_soft"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w")
    tk.Entry(pair_card, textvariable=v_child_id, font=("Consolas", 9)).grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=2)

    tk.Label(pair_card, text="Mã 8 ký tự:", bg=THEME["bg_cream_soft"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w")
    tk.Entry(pair_card, textvariable=v_pair_code, font=("Consolas", 11, "bold")).grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=2)

    tk.Label(pair_card, text="Tên máy tính:", bg=THEME["bg_cream_soft"], fg=THEME["ink_muted"], font=("Segoe UI", 9)).grid(row=3, column=0, sticky="w")
    tk.Entry(pair_card, textvariable=v_device_name, font=("Segoe UI", 9)).grid(row=3, column=1, sticky="ew", padx=(8, 0), pady=2)

    lbl_pair_info = tk.Label(
        pair_card,
        text="Trạng thái: chưa kiểm tra",
        bg=THEME["bg_cream_soft"],
        fg=THEME["ink_muted"],
        font=("Segoe UI", 9),
    )
    lbl_pair_info.grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 6))

    pair_btns = tk.Frame(pair_card, bg=THEME["bg_cream_soft"])
    pair_btns.grid(row=5, column=0, columnspan=2, sticky="ew")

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
                cfg = cur.to_agent_config(
                    child_id=cid,
                    pairing_code=code,
                    device_name=name,
                    base_config=base_config,
                )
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

            result = asyncio.run(_do())
            _enqueue("pair_result", result)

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
        _append_log("Đã xóa thông tin ghép đôi.")

    btn_pair = _make_toy_button(pair_btns, "Ghép đôi thiết bị", _on_pair, bg=THEME["emerald"], active_bg=THEME["emerald_dark"], font_size=9, pady=7)
    btn_pair.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
    _make_toy_button(pair_btns, "Xóa ghép đôi", _on_clear_pair, bg=THEME["rose"], active_bg=THEME["rose_dark"], font_size=9, pady=7).pack(side=tk.LEFT)

    pair_card.columnconfigure(1, weight=1)

    # ---------------- UI Sync Loop ----------------
    def _refresh_badge() -> None:
        label, bg, fg = format_status_badge(
            state["snapshot"], running=worker.is_running, paired=state["paired"]
        )
        badge_lbl.configure(text=label, bg=bg, fg=fg)

    def _refresh_pair_info() -> None:
        dev_id = load_device_id()
        cid = load_child_id()
        if state["paired"]:
            lbl_pair_info.configure(
                text=f"Đã ghép đôi · Device: {dev_id or '?'} · Child: {cid or '?'}",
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
        pct = compute_progress_pct(snap.used_minutes, snap.quota_minutes)
        lbl_remaining.configure(text=f"{snap.remaining_minutes} phút" if snap.quota_minutes > 0 else "Chưa có hạn mức")
        _draw_progress(pct, locked=snap.is_locked)
        lbl_online.configure(
            text="● Trực tuyến" if snap.online else "● Ngoại tuyến",
            fg=THEME["emerald_dark"] if snap.online else THEME["amber_dark"],
        )
        extra = f" · {snap.policy_name}" if snap.policy_name else ""
        if snap.is_locked and snap.lock_message:
            lbl_usage_sub.configure(text=f"Đang khóa: {snap.lock_message}", fg=THEME["rose_dark"])
        else:
            lbl_usage_sub.configure(text=f"Đã dùng {snap.used_minutes} / {snap.quota_minutes} phút{extra}", fg=THEME["ink_muted"])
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
                    text="Bắt đầu bảo vệ",
                    bg=THEME["emerald"],
                    activebackground=THEME["emerald_dark"],
                )
                lbl_online.configure(text="● Đã dừng", fg=THEME["ink_subtle"])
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
                    notebook.select(tab_home)
                else:
                    _append_log(f"Ghép đôi thất bại: {payload.error}")
                    messagebox.showerror("Ghép đôi thất bại", str(payload.error), parent=root)
            elif kind == "init_paired":
                state["paired"] = bool(payload)
                _refresh_pair_info()
                _refresh_badge()
                if not state["paired"]:
                    _append_log("Máy chưa ghép đôi. Hãy vào tab 'Cài đặt & Ghép đôi'.")
                else:
                    _append_log("Sẵn sàng! Bấm 'Bắt đầu bảo vệ' để chạy Agent.")
        root.after(UI_QUEUE_POLL_MS, _drain_queue)

    def _on_close() -> None:
        if worker.is_running:
            worker.stop()
            root.after(600, root.destroy)
        else:
            root.destroy()

    root.protocol("WM_DELETE_WINDOW", _on_close)

    # Initial async pairing status check
    def _check_initial_status() -> None:
        paired = asyncio.run(check_pairing_status(settings.to_agent_config(base_config=base_config)))
        _enqueue("init_paired", paired)

    threading.Thread(target=_check_initial_status, daemon=True).start()
    _draw_progress(0)
    root.after(UI_QUEUE_POLL_MS, _drain_queue)
    root.mainloop()
    return 0

