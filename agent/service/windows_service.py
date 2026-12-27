"""Windows Service wrapper and auto-start installer for OpenGuard Kids Agent."""

import asyncio
import subprocess
import sys
import threading
from pathlib import Path
from typing import Awaitable, Callable, Optional, Tuple

from agent.core.logging import get_logger

logger = get_logger("windows_service")

SERVICE_NAME = "OpenGuardKidsAgent"
SERVICE_DISPLAY_NAME = "OpenGuard Kids Windows Agent"
SERVICE_DESCRIPTION = (
    "Privacy-focused parental control agent: screen-time counter, process controller, and DNS proxy."
)

try:
    import servicemanager  # type: ignore
    import win32event  # type: ignore
    import win32service  # type: ignore
    import win32serviceutil  # type: ignore

    HAS_PYWIN32 = True
except ImportError:
    HAS_PYWIN32 = False


class AgentServiceRunner:
    """Thread-safe lifecycle controller for running the async agent loop inside a service."""

    def __init__(
        self,
        loop_coroutine_factory: Callable[[asyncio.Event], Awaitable[None]],
    ):
        self._factory = loop_coroutine_factory
        self._stop_requested = threading.Event()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._async_stop_event: Optional[asyncio.Event] = None

    @property
    def is_stop_requested(self) -> bool:
        return self._stop_requested.is_set()

    def request_stop(self) -> None:
        """Signal the running agent loop to shut down gracefully."""
        self._stop_requested.set()
        if self._loop and self._async_stop_event:
            try:
                self._loop.call_soon_threadsafe(self._async_stop_event.set)
            except RuntimeError:
                pass

    def run_blocking(self) -> None:
        """Start an event loop on the current thread and run until `request_stop()`."""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        stop_event = asyncio.Event()
        self._loop = loop
        self._async_stop_event = stop_event
        if self._stop_requested.is_set():
            stop_event.set()
        try:
            loop.run_until_complete(self._factory(stop_event))
        finally:
            loop.close()
            self._loop = None
            self._async_stop_event = None


def build_schtasks_install_command(
    python_executable: Optional[str] = None,
    working_dir: Optional[str] = None,
    extra_args: str = "--run",
) -> list[str]:
    """Build a Windows Task Scheduler command for auto-starting the Agent at logon."""
    py_exe = python_executable or sys.executable
    is_frozen_exe = (
        (python_executable is None and bool(getattr(sys, "frozen", False)))
        or Path(py_exe).name.lower() == "openguardkids.exe"
    )
    if is_frozen_exe:
        task_cmd = f'"{py_exe}" {extra_args}'.strip()
    else:
        task_cmd = f'"{py_exe}" -m agent.main {extra_args}'.strip()
    if working_dir:
        task_cmd = f'cmd /c cd /d "{working_dir}" && {task_cmd}'
    return [
        "schtasks",
        "/Create",
        "/F",
        "/TN",
        SERVICE_NAME,
        "/SC",
        "ONLOGON",
        "/RL",
        "HIGHEST",
        "/TR",
        task_cmd,
    ]


def build_schtasks_uninstall_command() -> list[str]:
    """Build the command to remove the OpenGuard Kids scheduled task."""
    return ["schtasks", "/Delete", "/F", "/TN", SERVICE_NAME]


def install_background_service(
    *,
    working_dir: Optional[str] = None,
    dry_run: bool = False,
) -> Tuple[bool, str]:
    """Install OpenGuard Kids Agent as a Windows auto-start background task/service."""
    if sys.platform != "win32" and not dry_run:
        return False, "Windows Service chỉ hỗ trợ trên hệ điều hành Windows."

    resolved_dir = working_dir or str(Path(__file__).resolve().parents[2])
    cmd = build_schtasks_install_command(working_dir=resolved_dir)
    if dry_run:
        return True, "DRY-RUN: " + " ".join(cmd)

    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode == 0:
        logger.info("Installed Windows background task '%s'", SERVICE_NAME)
        return True, f"Đã cài đặt dịch vụ chạy nền '{SERVICE_NAME}' thành công."
    error = (result.stderr or result.stdout or "Unknown error").strip()
    logger.warning("Failed to install background service: %s", error)
    return False, f"Không thể cài dịch vụ (cần quyền Administrator): {error}"


def uninstall_background_service(*, dry_run: bool = False) -> Tuple[bool, str]:
    """Remove the OpenGuard Kids Agent Windows background task/service."""
    if sys.platform != "win32" and not dry_run:
        return False, "Windows Service chỉ hỗ trợ trên hệ điều hành Windows."

    cmd = build_schtasks_uninstall_command()
    if dry_run:
        return True, "DRY-RUN: " + " ".join(cmd)

    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode == 0:
        logger.info("Removed Windows background task '%s'", SERVICE_NAME)
        return True, f"Đã gỡ dịch vụ chạy nền '{SERVICE_NAME}'."
    error = (result.stderr or result.stdout or "Unknown error").strip()
    return False, f"Không thể gỡ dịch vụ: {error}"


if HAS_PYWIN32:

    class OpenGuardWindowsService(win32serviceutil.ServiceFramework):  # type: ignore[misc]
        """Native pywin32 Windows Service implementation."""

        _svc_name_ = SERVICE_NAME
        _svc_display_name_ = SERVICE_DISPLAY_NAME
        _svc_description_ = SERVICE_DESCRIPTION

        def __init__(self, args):
            super().__init__(args)
            self.hWaitStop = win32event.CreateEvent(None, 0, 0, None)
            self._runner: Optional[AgentServiceRunner] = None

        def SvcStop(self):
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
            if self._runner:
                self._runner.request_stop()
            win32event.SetEvent(self.hWaitStop)

        def SvcDoRun(self):
            servicemanager.LogMsg(
                servicemanager.EVENTLOG_INFORMATION_TYPE,
                servicemanager.PYS_SERVICE_STARTED,
                (self._svc_name_, ""),
            )
            from agent.config import AgentConfig
            from agent.main import run_agent

            config = AgentConfig.from_env()
            self._runner = AgentServiceRunner(
                lambda stop_evt: run_agent(config, once=False, stop_event=stop_evt)
            )
            self._runner.run_blocking()
