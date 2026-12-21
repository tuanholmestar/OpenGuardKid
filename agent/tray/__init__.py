"""System Tray UI and Windows notification package for OpenGuard Kids Agent."""

from agent.tray.tray_app import AgentTrayApp, NotificationDispatcher, TrayStatusSnapshot

__all__ = [
    "AgentTrayApp",
    "NotificationDispatcher",
    "TrayStatusSnapshot",
]
