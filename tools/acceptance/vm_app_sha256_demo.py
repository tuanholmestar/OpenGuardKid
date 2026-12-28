"""Live Windows 11 VM F2/M3 Demo: SHA-256 anti-rename app blocking."""
import hashlib
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from agent.core.policy import AgentPolicy
from agent.core.process_controller import ProcessController


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def main() -> None:
    src = Path(r"C:\Windows\System32\PING.EXE")
    tmp_exe = Path(tempfile.gettempdir()) / "game_renamed_demo.exe"
    shutil.copy2(src, tmp_exe)
    digest = sha256_file(tmp_exe)

    print("=== OpenGuard Kids F2/M3 App Blocking (SHA-256 Anti-Rename) on Windows 11 VM ===")
    print(f"1. Copied PING.EXE -> {tmp_exe.name} (simulate renamed app bypass)")
    print(f"2. SHA-256: {digest[:36]}...")

    proc = subprocess.Popen(
        [str(tmp_exe), "-n", "30", "127.0.0.1"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(0.8)
    print(f"3. Started renamed process: {tmp_exe.name} (PID={proc.pid}, running={proc.poll() is None})")

    policy = AgentPolicy.from_dict({
        "id": "pol-vm-demo",
        "version": 1,
        "timezone": "Asia/Ho_Chi_Minh",
        "weekday_limit_min": 90,
        "weekend_limit_min": 150,
        "schedule_matrix": [[1] * 48 for _ in range(7)],
        "app_rules": [{
            "id": "rule-sha256-demo",
            "name": "Blocked App (SHA-256 Match)",
            "process_name": "original_blocked_app.exe",
            "sha256": digest,
            "group": "games",
            "blocked": True,
        }],
    })

    ctrl = ProcessController(dry_run=False)
    actions = ctrl.enforce(policy)
    time.sleep(0.5)
    for a in actions:
        print(f"4. Enforced: process={a.process_name}, pid={a.pid}, reason={a.reason}, terminated={a.terminated}")
    print(f"5. Verify process exited: poll()={proc.poll()} (running={proc.poll() is None})")

    try:
        tmp_exe.unlink()
    except OSError:
        pass


if __name__ == "__main__":
    main()
