"""Windows foreground activity and idle/locked state sampling."""

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass
from typing import Optional

import psutil


IDLE_THRESHOLD_SECONDS = 5 * 60
DESKTOP_READOBJECTS = 0x0001
UOI_NAME = 2


@dataclass(frozen=True)
class ActivitySample:
    """Single point-in-time sample of workstation activity."""

    state: str
    app_name: Optional[str]
    idle_seconds: int


def classify_device_state(
    idle_seconds: int,
    locked: bool,
    threshold: int = IDLE_THRESHOLD_SECONDS,
) -> str:
    """Classify workstation state as locked, idle, or active."""
    if locked:
        return "locked"
    if idle_seconds >= threshold:
        return "idle"
    return "active"


class WindowsActivitySource:
    """Collect active/idle/locked state and foreground process name on Windows."""

    def sample(self) -> ActivitySample:
        if os.name != "nt":
            raise OSError("WindowsActivitySource chỉ hoạt động trên Windows.")

        idle_seconds = self._get_idle_seconds()
        locked = self._is_workstation_locked()
        state = classify_device_state(idle_seconds, locked)
        app_name = self._get_foreground_process_name() if state == "active" else None
        return ActivitySample(state=state, app_name=app_name, idle_seconds=idle_seconds)

    @staticmethod
    def _get_idle_seconds() -> int:
        class LastInputInfo(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("dwTime", wintypes.DWORD),
            ]

        info = LastInputInfo()
        info.cbSize = ctypes.sizeof(LastInputInfo)
        user32 = ctypes.windll.user32
        user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LastInputInfo)]
        user32.GetLastInputInfo.restype = wintypes.BOOL
        if not user32.GetLastInputInfo(ctypes.byref(info)):
            raise ctypes.WinError()

        get_tick_count = ctypes.windll.kernel32.GetTickCount
        get_tick_count.restype = wintypes.DWORD
        elapsed_ms = (get_tick_count() - info.dwTime) & 0xFFFFFFFF
        return elapsed_ms // 1000

    @staticmethod
    def _is_workstation_locked() -> bool:
        user32 = ctypes.windll.user32
        user32.OpenInputDesktop.argtypes = [
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.DWORD,
        ]
        user32.OpenInputDesktop.restype = wintypes.HANDLE
        user32.GetUserObjectInformationW.argtypes = [
            wintypes.HANDLE,
            wintypes.INT,
            wintypes.LPVOID,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        user32.GetUserObjectInformationW.restype = wintypes.BOOL
        user32.CloseDesktop.argtypes = [wintypes.HANDLE]
        user32.CloseDesktop.restype = wintypes.BOOL
        desktop = user32.OpenInputDesktop(
            0,
            False,
            DESKTOP_READOBJECTS,
        )
        if not desktop:
            raise ctypes.WinError()

        try:
            name_buffer = ctypes.create_unicode_buffer(256)
            needed = wintypes.DWORD()
            if not user32.GetUserObjectInformationW(
                desktop,
                UOI_NAME,
                name_buffer,
                ctypes.sizeof(name_buffer),
                ctypes.byref(needed),
            ):
                raise ctypes.WinError()
            return name_buffer.value.casefold() == "winlogon"
        finally:
            user32.CloseDesktop(desktop)

    @staticmethod
    def _get_foreground_process_name() -> Optional[str]:
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        window = user32.GetForegroundWindow()
        if not window:
            return None

        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(process_id))
        if not process_id.value:
            return None

        try:
            return psutil.Process(process_id.value).name()
        except (
            psutil.NoSuchProcess,
            psutil.AccessDenied,
            psutil.ZombieProcess,
        ):
            return None
