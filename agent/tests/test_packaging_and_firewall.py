"""Unit tests for standalone PyInstaller resource resolution, .exe packaging, and DNS firewall lock."""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import agent.core.classification as classification_mod
from agent.core.classification import (
    ClassificationDataset,
    load_classification_dataset,
    resolve_bundled_data_path,
)
from agent.core.process_controller import ProcessController, ProcessInfo
from agent.main import get_runtime_env_candidate_paths, load_runtime_env_file
from agent.service.windows_service import build_schtasks_install_command

AGENT_DIR = Path(__file__).resolve().parents[1]
SPEC_PATH = AGENT_DIR / "openguard_kids.spec"
REPO_DATA_JSON = AGENT_DIR / "data" / "classification_domains.json"
FIREWALL_SCRIPT = AGENT_DIR / "scripts" / "harden-firewall-dns.ps1"
BUILD_EXE_SCRIPT = AGENT_DIR / "scripts" / "build-child-exe.ps1"


def _require_windows_powershell() -> str:
    if os.name != "nt":
        pytest.skip("Windows PowerShell 5.1 tests require Windows")
    ps_exe = shutil.which("powershell.exe")
    if ps_exe is None:
        pytest.skip("powershell.exe not available on PATH")
    return ps_exe


def _assert_ps51_parse_clean(ps_exe: str, script_path: Path) -> None:
    escaped = str(script_path).replace("'", "''")
    ast_cmd = (
        "$t=$null; $e=$null; "
        f"[System.Management.Automation.Language.Parser]::ParseFile('{escaped}', [ref]$t, [ref]$e) | Out-Null; "
        "if ($e.Count -gt 0) { $e | ForEach-Object { Write-Error $_ }; exit 1 }"
    )
    res = subprocess.run(
        [ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ast_cmd],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"PowerShell AST parse errors in {script_path.name}:\n{res.stderr}"


def test_resolve_bundled_data_path_normal_and_frozen_meipass(tmp_path, monkeypatch):
    # 1. Normal unfrozen repo mode
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)

    for rel in (
        "agent/data/classification_domains.json",
        "data/classification_domains.json",
        "classification_domains.json",
    ):
        resolved = resolve_bundled_data_path(rel)
        assert resolved == REPO_DATA_JSON
        assert resolved.exists()

    ds_repo = ClassificationDataset.load()
    assert len(ds_repo) >= 200
    assert ds_repo.group_for("facebook.com") == "cat-social"

    # 2. Simulated frozen PyInstaller _MEIPASS mode with real classification_domains.json
    fake_meipass = tmp_path / "_meipass_bundle"
    bundled_json = fake_meipass / "agent" / "data" / "classification_domains.json"
    bundled_json.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO_DATA_JSON, bundled_json)

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)
    monkeypatch.setattr(classification_mod, "_dataset", None)

    for rel in (
        "agent/data/classification_domains.json",
        "data/classification_domains.json",
        "classification_domains.json",
    ):
        assert resolve_bundled_data_path(rel) == bundled_json

    ds_frozen = load_classification_dataset()
    assert len(ds_frozen) == len(ds_repo)
    assert ds_frozen.group_for("roblox.com") == "cat-games"
    assert ds_frozen.group_for("khanacademy.org") == "cat-edu"

    # 3. Frozen mode fallback to repo path if _MEIPASS lacks the requested file
    empty_meipass = tmp_path / "_empty_meipass"
    empty_meipass.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(sys, "_MEIPASS", str(empty_meipass), raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "OpenGuardKids.exe"), raising=False)

    fallback = resolve_bundled_data_path("agent/data/classification_domains.json")
    assert fallback == REPO_DATA_JSON


def test_frozen_exe_runtime_env_service_command_and_process_protection(tmp_path, monkeypatch):
    # 1. ProcessController never terminates OpenGuardKids.exe
    controller = ProcessController(
        process_enumerator=lambda: [ProcessInfo(pid=8888, name="OpenGuardKids.exe")],
    )
    assert controller.is_protected(ProcessInfo(pid=8888, name="OpenGuardKids.exe")) is True

    # 2. Scheduled task command omits `-m agent.main` for standalone OpenGuardKids.exe
    frozen_cmd = build_schtasks_install_command(
        python_executable=r"C:\Program Files\OpenGuardKids\OpenGuardKids.exe",
        extra_args="--run --enforce --tray",
    )
    assert "-m agent.main" not in " ".join(frozen_cmd)
    assert r'"C:\Program Files\OpenGuardKids\OpenGuardKids.exe" --run --enforce --tray' in frozen_cmd[-1]

    py_cmd = build_schtasks_install_command(
        python_executable=r"C:\Python311\pythonw.exe",
        extra_args="--run",
    )
    assert "-m agent.main" in py_cmd[-1]

    # 3. Frozen runtime_env.json search path includes install directory beside OpenGuardKids.exe
    fake_install_dir = tmp_path / "ProgramFiles_OpenGuardKids"
    fake_install_dir.mkdir(parents=True, exist_ok=True)
    fake_exe = fake_install_dir / "OpenGuardKids.exe"
    fake_exe.write_bytes(b"MZ")
    (fake_install_dir / "runtime_env.json").write_text(
        json.dumps(
            {
                "OGK_BACKEND_URL": "https://192.168.1.10:8443",
                "OGK_ED25519_PUBLIC_KEY_PEM": "MCowBQYDK2VwAyEAtestbundledkey",
                "OGK_TLS_PINS_SHA256": "AA" * 32,
            }
        ),
        encoding="utf-8",
    )

    fake_local_appdata = tmp_path / "KidLocalAppData"
    monkeypatch.setenv("LOCALAPPDATA", str(fake_local_appdata))
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "FakeProgramData"))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe), raising=False)

    candidates = get_runtime_env_candidate_paths()
    assert fake_install_dir / "runtime_env.json" in candidates

    fake_env: dict[str, str] = {}
    loaded = load_runtime_env_file(environ=fake_env)
    assert loaded["OGK_BACKEND_URL"] == "https://192.168.1.10:8443"
    assert fake_env["OGK_TLS_PINS_SHA256"] == "AA" * 32


def test_pyinstaller_spec_valid_syntax_and_required_entries():
    assert SPEC_PATH.exists(), "agent/openguard_kids.spec must exist"
    spec_text = SPEC_PATH.read_text(encoding="utf-8")

    # Must be valid Python syntax
    ast.parse(spec_text, filename=str(SPEC_PATH))

    assert 'name="OpenGuardKids"' in spec_text or "name='OpenGuardKids'" in spec_text
    assert "console=False" in spec_text
    assert "classification_domains.json" in spec_text
    assert '"agent/data"' in spec_text or "'agent/data'" in spec_text

    for required_import in (
        "pystray._win32",
        "PIL._tkinter_finder",
        "websockets",
        "cryptography",
        "win32crypt",
        "agent.tray.kid_companion",
        "agent.service.ws_agent_client",
    ):
        assert required_import in spec_text, f"Missing hidden import in spec: {required_import}"


def test_powershell_scripts_pure_ascii_and_ps51_syntax():
    for script in (FIREWALL_SCRIPT, BUILD_EXE_SCRIPT):
        assert script.exists(), f"Missing script: {script}"
        raw = script.read_bytes()
        non_ascii = [idx for idx, b in enumerate(raw) if b >= 128]
        assert not non_ascii, f"{script.name} must be pure 7-bit ASCII (non-ASCII at byte offsets {non_ascii[:5]})"

    ps_exe = _require_windows_powershell()
    _assert_ps51_parse_clean(ps_exe, FIREWALL_SCRIPT)
    _assert_ps51_parse_clean(ps_exe, BUILD_EXE_SCRIPT)


def test_build_child_exe_script_check_only_and_dry_run():
    ps_exe = _require_windows_powershell()

    for flag in ("-CheckOnly", "-DryRun"):
        res = subprocess.run(
            [
                ps_exe,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(BUILD_EXE_SCRIPT),
                flag,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"build-child-exe.ps1 {flag} failed:\n{res.stdout}\n{res.stderr}"
        assert "Validated Install-OpenGuardKids.ps1 AST syntax (0 errors)" in res.stdout
        assert "OpenGuardKids.exe" in res.stdout
        assert "OpenGuardKids-Child-Installer" in res.stdout
        assert "Install-OpenGuardKids.ps1" in res.stdout
        for helper_name in (
            "vm-dns-hardening.ps1",
            "harden-acl.ps1",
            "harden-firewall-dns.ps1",
            "restore-dns.ps1",
        ):
            assert helper_name in res.stdout


def test_harden_firewall_dns_dry_run_scoped_rules_and_revert():
    ps_exe = _require_windows_powershell()

    agent_exe = r"C:\Program Files\OpenGuardKids\OpenGuardKids.exe"
    chrome_exe = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    edge_exe = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    firefox_exe = r"C:\Program Files\Mozilla Firefox\firefox.exe"

    # 1. Explicit browser list + -IncludeNslookup in -DryRun mode (requires zero Admin rights)
    cmd = (
        f"& '{ str(FIREWALL_SCRIPT).replace(chr(39), chr(39)*2) }' "
        f"-DryRun -IncludeNslookup "
        f"-AgentExePath '{agent_exe}' "
        f"-BrowserExePaths @('{chrome_exe}', '{edge_exe}', '{firefox_exe}')"
    )
    res = subprocess.run(
        [ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"harden-firewall-dns.ps1 -DryRun failed:\n{res.stdout}\n{res.stderr}"

    rule_lines = [
        line.strip()
        for line in res.stdout.splitlines()
        if "New-NetFirewallRule" in line
    ]
    assert len(rule_lines) >= 16  # 2 Agent Allow + 3 browsers * 4 Block + 2 nslookup Block

    # Verify Agent Outbound Allow UDP/TCP 53 rules exist
    allow_lines = [line for line in rule_lines if "-Action Allow" in line]
    assert len(allow_lines) == 2
    assert any("OpenGuardKids-DNS-Allow-Agent" in line and "-Protocol UDP" in line for line in allow_lines)
    assert any("OpenGuardKids-DNS-Allow-Agent-TCP53" in line and "-Protocol TCP" in line for line in allow_lines)
    for allow_line in allow_lines:
        assert f'-Program "{agent_exe}"' in allow_line
        assert '-Group "OpenGuardKids-DNS"' in allow_line
        assert "-RemotePort 53" in allow_line

    # CRITICAL INVARIANT: Every single Block rule MUST be scoped to a specific -Program
    # (NEVER an unscoped blanket UDP/TCP 53 block, and NEVER targeting OpenGuardKids.exe / python!)
    block_lines = [line for line in rule_lines if "-Action Block" in line]
    assert len(block_lines) == 14  # 3 browsers * 4 rules + 2 nslookup rules

    program_re = re.compile(r'-Program\s+"([^"]+)"')
    for block_line in block_lines:
        assert '-Group "OpenGuardKids-DNS"' in block_line
        match = program_re.search(block_line)
        assert match is not None, f"Unscoped Block rule emitted (would break Local DNS Proxy!): {block_line}"
        prog_val = match.group(1).strip()
        assert prog_val.lower() not in ("", "*", "any")
        assert "openguardkids.exe" not in prog_val.lower()
        assert "python.exe" not in prog_val.lower()
        assert "pythonw.exe" not in prog_val.lower()

        # Direct port 53 blocks must exclude 127.0.0.1 (use non-loopback 0-126 & 128-255 ranges)
        if "-RemotePort 53" in block_line:
            assert "0.0.0.0-126.255.255.255" in block_line
            assert "128.0.0.0-255.255.255.255" in block_line
            assert '"127.0.0.1"' not in block_line

    # Verify DoH/DoQ public resolver IPs are covered on TCP & UDP 443
    doh_lines = [line for line in block_lines if "443" in line]
    assert len(doh_lines) == 6  # 3 browsers * (TCP + UDP)
    for resolver_ip in ("1.1.1.1", "1.0.0.1", "8.8.8.8", "8.8.4.4", "9.9.9.9", "149.112.112.112"):
        assert all(resolver_ip in line for line in doh_lines)

    # 2. Default auto-detect -DryRun also succeeds with 0 unscoped Block rules
    auto_res = subprocess.run(
        [ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(FIREWALL_SCRIPT), "-DryRun"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert auto_res.returncode == 0, auto_res.stderr
    for line in auto_res.stdout.splitlines():
        if "New-NetFirewallRule" in line and "-Action Block" in line:
            assert program_re.search(line) is not None

    # 3. -Revert -DryRun exits 0 and emits Remove-NetFirewallRule cleanup commands
    rev_res = subprocess.run(
        [
            ps_exe,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(FIREWALL_SCRIPT),
            "-Revert",
            "-DryRun",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert rev_res.returncode == 0, rev_res.stderr
    assert 'Remove-NetFirewallRule -Group "OpenGuardKids-DNS"' in rev_res.stdout
    assert 'Get-NetFirewallRule -Name "OpenGuardKids-DNS-*"' in rev_res.stdout
