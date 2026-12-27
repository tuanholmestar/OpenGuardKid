"""Focused tests for the visible-indicator fail-safe (F5-C).

The agent must stop safely (never fall back to hidden/background monitoring) when
it cannot display its required tray indicator: missing deps, icon creation failure,
thread startup failure, or unexpected runtime failure in the icon thread.
"""

import asyncio

import pytest

import agent.tray.tray_app as tray_module
from agent.tray.tray_app import AgentTrayApp, NotificationDispatcher, TrayStatusSnapshot
from agent.main import _start_tray_or_stop


class _MenuItem:
    def __init__(self, *args, **kwargs):
        self.args = args


class _Menu:
    def __init__(self, *items):
        self.items = items


class _FakePystray:
    Menu = _Menu
    MenuItem = _MenuItem
    Icon = None  # set per-test
    SEPARATOR = object()


def _make_tray(on_quit=None, dispatcher=None):
    return AgentTrayApp(
        status_provider=lambda: TrayStatusSnapshot(paired=True, online=True),
        dispatcher=dispatcher or NotificationDispatcher(),
        on_quit=on_quit,
    )


def _install_fake_pystray(monkeypatch, icon_factory):
    monkeypatch.setattr(tray_module, "HAS_PYSTRAY", True)
    monkeypatch.setattr(tray_module, "_create_shield_icon_image", lambda: object())
    fake = type(
        "FakePystray",
        (),
        {
            "Menu": _Menu,
            "MenuItem": _MenuItem,
            "Icon": icon_factory,
            "SEPARATOR": object(),
        },
    )
    monkeypatch.setattr(tray_module, "pystray", fake, raising=False)


def _install_thread_fake(monkeypatch, behavior):
    """behavior: 'raise_start' or 'run_sync'."""

    class FakeThread:
        def __init__(self, target=None, daemon=None, **kwargs):
            self._target = target
            self._daemon = daemon
            self._alive = False

        def start(self):
            if behavior == "raise_start":
                raise RuntimeError("cannot start thread")
            # run synchronously so runtime failures are deterministic
            self._alive = True
            try:
                self._target()
            finally:
                self._alive = False

        def is_alive(self):
            return self._alive

    monkeypatch.setattr(tray_module.threading, "Thread", FakeThread)


def test_tray_icon_creation_failure_calls_on_quit(monkeypatch):
    def icon_raises(*args, **kwargs):
        raise OSError("no desktop")

    _install_fake_pystray(monkeypatch, icon_raises)
    stopped = []
    tray = _make_tray(on_quit=lambda: stopped.append(True))

    assert tray.start() is False
    assert stopped == [True]
    assert tray._icon is None
    assert tray.is_running is False


def test_tray_thread_start_failure_calls_on_quit(monkeypatch):
    class _FakeIcon:
        def __init__(self, *args, **kwargs):
            pass

        def run(self):
            return None

        def stop(self):
            return None

    _install_fake_pystray(monkeypatch, _FakeIcon)
    _install_thread_fake(monkeypatch, "raise_start")
    stopped = []
    tray = _make_tray(on_quit=lambda: stopped.append(True))

    assert tray.start() is False
    assert stopped == [True]
    assert tray._icon is None
    assert tray._thread is None


def test_tray_runtime_failure_invokes_on_quit(monkeypatch):
    class _RaisingIcon:
        def __init__(self, *args, **kwargs):
            pass

        def run(self):
            raise RuntimeError("tray crashed")

        def stop(self):
            return None

    _install_fake_pystray(monkeypatch, _RaisingIcon)
    _install_thread_fake(monkeypatch, "run_sync")
    stopped = []
    tray = _make_tray(on_quit=lambda: stopped.append(True))

    # start returns True (thread spawned) but the runtime failure must trigger stop
    assert tray.start() is True
    assert stopped == [True]
    assert tray.is_running is False


def test_tray_stop_is_idempotent_and_clears_running(monkeypatch):
    import threading
    import time

    released = threading.Event()

    class _BlockingIcon:
        def __init__(self, *args, **kwargs):
            pass

        def run(self):
            released.wait(timeout=5)

        def stop(self):
            released.set()

    _install_fake_pystray(monkeypatch, _BlockingIcon)
    tray = _make_tray()
    assert tray.start() is True
    # wait for the icon thread to actually be running
    for _ in range(200):
        if tray.is_running:
            break
        time.sleep(0.01)
    assert tray.is_running is True
    tray.stop()
    assert tray.is_running is False
    tray.stop()  # idempotent, no error


def test_start_tray_or_stop_sets_event_on_failure():
    class _FailTray:
        def start(self):
            return False

    class _OkTray:
        def start(self):
            return True

    stop_event = asyncio.Event()
    assert _start_tray_or_stop(_FailTray(), stop_event) is False
    assert stop_event.is_set() is True

    stop_event2 = asyncio.Event()
    assert _start_tray_or_stop(_OkTray(), stop_event2) is True
    assert stop_event2.is_set() is False