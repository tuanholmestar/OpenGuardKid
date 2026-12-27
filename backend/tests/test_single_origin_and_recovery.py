"""Unit tests for single-origin Dashboard SPA serving, password recovery CLI, and IP_HASH_SECRET seeding."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.main import (
    RESERVED_SPA_PREFIXES,
    configure_dashboard_spa,
    should_serve_dashboard,
)
from backend.app.models import AuditLog, Parent, Session as SessionModel
from backend.app.services.audit_log import get_audit_log_plaintext
from backend.app.services.auth import verify_password
from backend.scripts.reset_password import (
    ParentNotFoundError,
    PasswordValidationError,
    main as reset_password_main,
    reset_parent_password,
)
from backend.scripts.seed_demo import ensure_demo_ed25519_keys, parse_env_file

ALLOWED_ORIGIN = "http://localhost:5173"


@pytest.fixture
def tmp_dist(tmp_path: Path) -> Path:
    """Create a temporary Vite-like `dist/` directory alongside an outside sibling secret file."""
    outside_secret = tmp_path / "secret.txt"
    outside_secret.write_text("TOP_SECRET_OUTSIDE_DIST", encoding="utf-8")

    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)

    (dist_dir / "index.html").write_text(
        "<!doctype html><html><body><div id='root'>OpenGuard SPA</div></body></html>",
        encoding="utf-8",
    )
    (dist_dir / "favicon.svg").write_text("<svg>ogk-icon</svg>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('ogk-dashboard-bundle');", encoding="utf-8")
    return dist_dir


class TestSingleOriginDashboardSPA:
    """Tests for `should_serve_dashboard` and `configure_dashboard_spa`."""

    def test_should_serve_dashboard_env_modes(self, tmp_dist: Path, tmp_path: Path, monkeypatch):
        empty_dir = tmp_path / "no_dist"

        # Default "auto": disabled when PYTEST_CURRENT_TEST is set, enabled when unset + index.html exists
        monkeypatch.delenv("OGK_SERVE_DASHBOARD", raising=False)
        monkeypatch.setenv("PYTEST_CURRENT_TEST", "test_case")
        assert should_serve_dashboard(tmp_dist) is False

        monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
        assert should_serve_dashboard(tmp_dist) is True
        assert should_serve_dashboard(empty_dir) is False

        # "true" forces enable when index.html exists even under pytest
        monkeypatch.setenv("PYTEST_CURRENT_TEST", "test_case")
        monkeypatch.setenv("OGK_SERVE_DASHBOARD", "true")
        assert should_serve_dashboard(tmp_dist) is True
        assert should_serve_dashboard(empty_dir) is False

        # "false" disables even when index.html exists and PYTEST_CURRENT_TEST is unset
        monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
        monkeypatch.setenv("OGK_SERVE_DASHBOARD", "false")
        assert should_serve_dashboard(tmp_dist) is False

    def test_configure_dashboard_spa_serves_root_fallback_and_static_assets(self, tmp_dist: Path):
        test_app = FastAPI()
        assert configure_dashboard_spa(test_app, tmp_dist) is True

        with TestClient(test_app) as c:
            # GET / -> index.html
            root_resp = c.get("/")
            assert root_resp.status_code == 200
            assert "text/html" in root_resp.headers["content-type"]
            assert "OpenGuard SPA" in root_resp.text

            # GET /dashboard/overview -> SPA fallback to index.html
            spa_resp = c.get("/dashboard/overview")
            assert spa_resp.status_code == 200
            assert "text/html" in spa_resp.headers["content-type"]
            assert "OpenGuard SPA" in spa_resp.text

            # GET /assets/app.js -> exact JS asset file
            asset_resp = c.get("/assets/app.js")
            assert asset_resp.status_code == 200
            assert "ogk-dashboard-bundle" in asset_resp.text

            # GET /favicon.svg -> exact static file inside dist_dir
            icon_resp = c.get("/favicon.svg")
            assert icon_resp.status_code == 200
            assert "<svg>ogk-icon</svg>" in icon_resp.text

            # Non-GET method on SPA route must not be served by GET-only catch-all
            post_resp = c.post("/dashboard/overview")
            assert post_resp.status_code == 405

    def test_configure_dashboard_spa_blocks_path_traversal(self, tmp_dist: Path):
        test_app = FastAPI()
        assert configure_dashboard_spa(test_app, tmp_dist) is True

        traversal_probes = [
            "/../../etc/passwd",
            "/%2e%2e/%2e%2e/etc/passwd",
            "/%2e%2e/secret.txt",
            "/..%5csecret.txt",
            "/%2e%2e%5csecret.txt",
        ]
        with TestClient(test_app) as c:
            for probe in traversal_probes:
                resp = c.get(probe)
                assert "TOP_SECRET_OUTSIDE_DIST" not in resp.text, f"Leaked sibling file via {probe}"
                assert "root:x:0:0" not in resp.text, f"Leaked /etc/passwd via {probe}"
                assert resp.status_code in (200, 404)
                if resp.status_code == 200:
                    assert "OpenGuard SPA" in resp.text

    def test_configure_dashboard_spa_returns_404_json_for_reserved_api_prefixes(
        self, tmp_dist: Path
    ):
        test_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        assert configure_dashboard_spa(test_app, tmp_dist) is True

        with TestClient(test_app) as c:
            for path in ("/api/does-not-exist", "/auth/nope"):
                resp = c.get(path)
                assert resp.status_code == 404
                assert resp.headers["content-type"].startswith("application/json")
                assert resp.json() == {"detail": "Not Found"}
                assert "OpenGuard SPA" not in resp.text

            for prefix in sorted(RESERVED_SPA_PREFIXES):
                probe_url = f"/{prefix}" if "." in prefix else f"/{prefix}/unknown-subroute"
                resp = c.get(probe_url)
                assert resp.status_code == 404, f"Prefix {prefix!r} did not return 404 JSON"
                assert resp.headers["content-type"].startswith("application/json")
                assert "OpenGuard SPA" not in resp.text

    def test_configure_dashboard_spa_returns_false_when_dist_missing(self, tmp_path: Path):
        test_app = FastAPI()
        assert configure_dashboard_spa(test_app, tmp_path / "missing_dist") is False


class TestParentPasswordRecoveryCLI:
    """Tests for `backend.scripts.reset_password` CLI and service function."""

    def test_reset_password_cli_updates_hash_clears_lockout_revokes_sessions_and_audits(
        self, engine, temp_db_path, capsys
    ):
        from backend.app.main import app as main_app

        db_url = f"sqlite:///{Path(temp_db_path).as_posix()}"

        def override_get_db():
            with Session(engine) as session:
                try:
                    yield session
                    session.commit()
                except Exception:
                    session.rollback()
                    raise

        main_app.dependency_overrides[get_db] = override_get_db
        try:
            with TestClient(main_app) as session_client:
                email = "family.admin@example.com"
                old_pw = "OldFamilyPass123!"
                new_pw = "RecoveredFamilyPass456!"

                reg = session_client.post(
                    "/auth/register",
                    json={
                        "full_name": "Family Admin",
                        "email": email,
                        "password": old_pw,
                        "confirm_password": old_pw,
                        "consent_accepted": True,
                    },
                    headers={"Origin": ALLOWED_ORIGIN},
                )
                assert reg.status_code == 201
                parent_id = reg.json()["user"]["id"]

                # Confirm existing session works before reset
                assert session_client.get("/auth/me").status_code == 200

                # Trigger 5 failed logins to lock out the account
                with TestClient(main_app) as attacker_client:
                    for _ in range(5):
                        bad = attacker_client.post(
                            "/auth/login",
                            json={"email": email, "password": "WrongPassword999!"},
                            headers={"Origin": ALLOWED_ORIGIN},
                        )
                        assert bad.status_code == 401

                    locked = attacker_client.post(
                        "/auth/login",
                        json={"email": email, "password": old_pw},
                        headers={"Origin": ALLOWED_ORIGIN},
                    )
                    assert locked.status_code == 429

                with Session(engine) as check_db:
                    locked_parent = check_db.get(Parent, parent_id)
                    assert locked_parent is not None
                    assert locked_parent.failed_login_attempts >= 5
                    assert locked_parent.locked_until is not None
                    old_hash = locked_parent.password_hash
                    active_sessions_before = (
                        check_db.execute(
                            select(SessionModel).where(SessionModel.user_id == parent_id)
                        )
                        .scalars()
                        .all()
                    )
                    assert len(active_sessions_before) >= 1

                # Run CLI with mixed-case email to verify case-insensitive lookup
                capsys.readouterr()
                exit_code = reset_password_main(
                    [
                        "--email",
                        "  FAMILY.ADMIN@Example.COM ",
                        "--password",
                        new_pw,
                        "--database-url",
                        db_url,
                    ]
                )
                assert exit_code == 0
                captured = capsys.readouterr()
                assert email in captured.out
                assert new_pw not in captured.out
                assert new_pw not in captured.err

                # Verify DB state: Argon2id hash updated, lockout cleared, sessions deleted, audit logged
                with Session(engine) as check_db:
                    updated_parent = check_db.get(Parent, parent_id)
                    assert updated_parent is not None
                    assert updated_parent.password_hash != old_hash
                    assert updated_parent.password_hash.startswith("$argon2")
                    assert verify_password(new_pw, updated_parent.password_hash) is True
                    assert verify_password(old_pw, updated_parent.password_hash) is False
                    assert updated_parent.failed_login_attempts == 0
                    assert updated_parent.locked_until is None

                    remaining_sessions = (
                        check_db.execute(
                            select(SessionModel).where(SessionModel.user_id == parent_id)
                        )
                        .scalars()
                        .all()
                    )
                    assert remaining_sessions == []

                    reset_logs = (
                        check_db.execute(
                            select(AuditLog).where(
                                AuditLog.parent_id == parent_id,
                                AuditLog.action == "password_reset_cli",
                            )
                        )
                        .scalars()
                        .all()
                    )
                    assert len(reset_logs) == 1
                    old_plain, new_plain = get_audit_log_plaintext(reset_logs[0])
                    assert old_plain is not None and "was_locked" in old_plain
                    assert new_plain is not None and "password_reset" in new_plain
                    assert new_pw not in (old_plain or "")
                    assert new_pw not in (new_plain or "")

                # Previously active browser session must now be rejected (401)
                assert session_client.get("/auth/me").status_code == 401

                # Old password fails (401), new password logs in cleanly (200)
                with TestClient(main_app) as fresh_client:
                    old_login = fresh_client.post(
                        "/auth/login",
                        json={"email": email, "password": old_pw},
                        headers={"Origin": ALLOWED_ORIGIN},
                    )
                    assert old_login.status_code == 401

                    new_login = fresh_client.post(
                        "/auth/login",
                        json={"email": email, "password": new_pw},
                        headers={"Origin": ALLOWED_ORIGIN},
                    )
                    assert new_login.status_code == 200
                    assert new_login.json()["user"]["id"] == parent_id
        finally:
            main_app.dependency_overrides.clear()

    def test_reset_password_rejects_weak_password_and_unknown_email(
        self, engine, temp_db_path, test_parent, capsys
    ):
        db_url = f"sqlite:///{Path(temp_db_path).as_posix()}"
        original_hash = test_parent.password_hash

        # Weak password (< 10 chars) -> non-zero exit code & unchanged hash
        weak_pw = "Short123!"
        capsys.readouterr()
        rc_weak = reset_password_main(
            [
                "--email",
                test_parent.email,
                "--password",
                weak_pw,
                "--database-url",
                db_url,
            ]
        )
        assert rc_weak != 0
        captured_weak = capsys.readouterr()
        assert weak_pw not in captured_weak.out
        assert weak_pw not in captured_weak.err

        with Session(engine) as check_db:
            unchanged = check_db.get(Parent, test_parent.id)
            assert unchanged is not None
            assert unchanged.password_hash == original_hash

        with pytest.raises(PasswordValidationError):
            reset_parent_password(email=test_parent.email, new_password="123456789", database_url=db_url)

        # Unknown email -> non-zero exit code
        valid_pw = "ValidLongPassword123!"
        capsys.readouterr()
        rc_unknown = reset_password_main(
            [
                "--email",
                "does-not-exist@example.com",
                "--password",
                valid_pw,
                "--database-url",
                db_url,
            ]
        )
        assert rc_unknown != 0
        captured_unknown = capsys.readouterr()
        assert valid_pw not in captured_unknown.out
        assert valid_pw not in captured_unknown.err

        with pytest.raises(ParentNotFoundError):
            reset_parent_password(
                email="does-not-exist@example.com",
                new_password=valid_pw,
                database_url=db_url,
            )

    def test_reset_password_succeeds_even_without_aes_gcm_key(
        self, db_session, test_parent, monkeypatch
    ):
        monkeypatch.delenv("OGK_AES_GCM_KEY", raising=False)
        test_parent.failed_login_attempts = 5
        test_parent.locked_until = datetime.now(timezone.utc) + timedelta(minutes=15)
        db_session.commit()

        new_pw = "FallbackAuditPass2026!"
        res = reset_parent_password(
            email=test_parent.email,
            new_password=new_pw,
            db=db_session,
        )
        assert res["parent_id"] == test_parent.id
        assert verify_password(new_pw, test_parent.password_hash) is True
        assert test_parent.failed_login_attempts == 0
        assert test_parent.locked_until is None

        log = (
            db_session.execute(
                select(AuditLog).where(
                    AuditLog.parent_id == test_parent.id,
                    AuditLog.action == "password_reset_cli",
                )
            )
            .scalars()
            .one()
        )
        assert log.old_value is not None
        assert new_pw not in (log.old_value or "")
        assert new_pw not in (log.new_value or "")


class TestSeedDemoIpHashSecret:
    """Tests for `IP_HASH_SECRET` provisioning in `backend/scripts/seed_demo.py`."""

    def test_seed_demo_provisions_ip_hash_secret_without_overwriting_existing(
        self, tmp_path: Path, monkeypatch
    ):
        import backend.app.core.config as app_config

        for key in (
            "POLICY_ED25519_PRIVATE_KEY_B64",
            "POLICY_ED25519_PUBLIC_KEY_B64",
            "POLICY_SIGNING_KEY_ID",
            "IP_HASH_SECRET",
        ):
            monkeypatch.delenv(key, raising=False)

        env_file = tmp_path / ".env"
        ensure_demo_ed25519_keys(env_path=env_file, write_env=True)

        parsed_1 = parse_env_file(env_file)
        assert "IP_HASH_SECRET" in parsed_1
        generated_secret = parsed_1["IP_HASH_SECRET"]
        assert len(generated_secret) >= 32
        assert generated_secret != "dev-ip-hash-secret-change-in-production"

        # Verify generated secret satisfies production `_validate_ip_hash_secret()`
        monkeypatch.setattr(app_config, "IS_PRODUCTION", True)
        monkeypatch.setattr(app_config, "IP_HASH_SECRET_ENV", generated_secret)
        app_config._validate_ip_hash_secret()

        # Re-running against same .env preserves existing secret
        ensure_demo_ed25519_keys(env_path=env_file, write_env=True)
        parsed_2 = parse_env_file(env_file)
        assert parsed_2["IP_HASH_SECRET"] == generated_secret

        # Pre-existing custom IP_HASH_SECRET in a separate .env is never overwritten
        custom_env = tmp_path / "custom.env"
        custom_secret = "custom-family-ip-hash-secret-0123456789abcdef"
        custom_env.write_text(f"IP_HASH_SECRET={custom_secret}\n", encoding="utf-8")
        ensure_demo_ed25519_keys(env_path=custom_env, write_env=True)
        parsed_custom = parse_env_file(custom_env)
        assert parsed_custom["IP_HASH_SECRET"] == custom_secret
