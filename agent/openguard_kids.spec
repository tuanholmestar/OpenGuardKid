# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for OpenGuard Kids standalone Windows Agent (`OpenGuardKids.exe`).

Builds a windowless (`console=False`) `--onedir` distribution under `dist/OpenGuardKids/`
with bundled classification domains (`agent/data/classification_domains.json` -> `agent/data`)
so no Python installation is required on the child's Windows PC.
"""

import importlib.util
from pathlib import Path

AGENT_DIR = Path(SPECPATH).resolve()
REPO_ROOT = AGENT_DIR.parent
ENTRY_SCRIPT = str(AGENT_DIR / "main.py")
CLASSIFICATION_JSON = str(AGENT_DIR / "data" / "classification_domains.json")

HIDDEN_IMPORTS = [
    "pystray._win32",
    "PIL._tkinter_finder",
    "websockets",
    "cryptography",
    "agent.tray.kid_companion",
    "agent.service.ws_agent_client",
    "agent.tray.tray_app",
    "agent.service.agent_service",
    "agent.service.backend_sync",
    "agent.service.heartbeat",
    "agent.service.pairing",
    "agent.service.policy_sync",
    "agent.service.windows_service",
    "agent.core.classification",
    "agent.core.dns_proxy",
    "agent.core.process_controller",
    "agent.storage.credentials",
    "agent.storage.event_store",
]

# Best-effort optional pywin32 modules (DPAPI already works via ctypes.windll.crypt32).
for _optional_mod in (
    "win32crypt",
    "servicemanager",
    "win32event",
    "win32service",
    "win32serviceutil",
):
    if importlib.util.find_spec(_optional_mod) is not None:
        HIDDEN_IMPORTS.append(_optional_mod)

DATAS = [
    (CLASSIFICATION_JSON, "agent/data"),
]

block_cipher = None

a = Analysis(
    [ENTRY_SCRIPT],
    pathex=[str(REPO_ROOT)],
    binaries=[],
    datas=DATAS,
    hiddenimports=HIDDEN_IMPORTS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "_pytest"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OpenGuardKids",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="OpenGuardKids",
)
