"""Live Windows 11 VM NT1/NT3/NT4 Demo: Guardy Kid Companion UI."""
import time
import traceback

try:
    from agent.tray.kid_companion import KidCompanionUI
    from agent.tray.tray_app import TrayStatusSnapshot

    snap = TrayStatusSnapshot(
        paired=True,
        online=True,
        state="active",
        used_minutes=35,
        quota_minutes=90,
        remaining_minutes=55,
        is_locked=False,
        lock_message="",
        paused_until=None,
        policy_name="Policy Be Minh (v3)",
        dns_proxy_active=True,
    )
    ui = KidCompanionUI(
        status_provider=lambda: snap,
        headless=False,
        auto_show_on_start=True,
    )
    ok = ui.start()
    print(f"KidCompanionUI.start() -> {ok}")
    time.sleep(1.5)
    ui.show_main_window()
    time.sleep(12.0)
except Exception:
    traceback.print_exc()
    time.sleep(5.0)
