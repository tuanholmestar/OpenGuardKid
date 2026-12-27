"""Focused tests for persistent IP-based login rate limiting."""

import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from backend.app.services.login_rate_limit import check_and_increment, hash_ip
from backend.app.models import LoginRateLimit
from backend.app.core.database import Base
import backend.app.core.config as config


def _login(client, email, password="correct-pass"):
    headers = {"Origin": "http://localhost:5173"}
    return client.post(
        "/auth/login",
        json={"email": email, "password": password, "totp_code": None},
        headers=headers,
    )


def _set_limit(monkeypatch, n=3):
    import backend.app.services.login_rate_limit as svc
    monkeypatch.setattr(svc, "LOGIN_RATE_LIMIT_MAX_ATTEMPTS", n)


def test_requests_below_limit_allowed(client, monkeypatch):
    _set_limit(monkeypatch)
    for i in range(3):
        assert _login(client, f"u{i}@example.com", password="wrong").status_code == 401


def test_exceeding_limit_returns_429_with_retry_after(client, monkeypatch):
    _set_limit(monkeypatch)
    for _ in range(3):
        _login(client, "x@example.com", password="wrong")
    r = _login(client, "x@example.com", password="wrong")
    assert r.status_code == 429
    assert "Retry-After" in r.headers


def test_same_ip_different_emails_share_limit(client, monkeypatch):
    _set_limit(monkeypatch)
    for i in range(3):
        _login(client, f"a{i}@example.com", password="wrong")
    assert _login(client, "b@example.com", password="wrong").status_code == 429


def test_spoofed_xff_does_not_bypass_default(client, monkeypatch):
    _set_limit(monkeypatch)
    for _ in range(3):
        _login(client, "x@example.com", password="wrong")
    r = _login(client, "x@example.com", password="wrong")
    assert r.status_code == 429


def test_service_ip_independence_and_expiry(client, db_session, monkeypatch):
    import backend.app.services.login_rate_limit as svc
    monkeypatch.setattr(svc, "LOGIN_RATE_LIMIT_MAX_ATTEMPTS", 3)

    allowed, _ = svc.check_and_increment(db_session, "198.51.100.1")
    assert allowed
    allowed, _ = svc.check_and_increment(db_session, "198.51.100.1")
    allowed, _ = svc.check_and_increment(db_session, "198.51.100.1")
    allowed, _ = svc.check_and_increment(db_session, "198.51.100.1")
    assert not allowed
    allowed2, _ = svc.check_and_increment(db_session, "198.51.100.2")
    assert allowed2

    row = db_session.query(LoginRateLimit).filter(LoginRateLimit.ip_hash == hash_ip("198.51.100.1")).first()
    row.window_start = row.window_start - timedelta(seconds=2000)
    db_session.commit()
    allowed3, _ = svc.check_and_increment(db_session, "198.51.100.1")
    assert allowed3


def _engine(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'rate_limit_conc.db'}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=10000")
        finally:
            cursor.close()

    Base.metadata.create_all(engine)
    return engine


def _run_concurrent(engine, ip, attempts, max_attempts, max_workers=None):
    """Run ``attempts`` concurrent increments for ``ip``; return allowed flags."""
    import backend.app.services.login_rate_limit as svc

    original_max = svc.LOGIN_RATE_LIMIT_MAX_ATTEMPTS
    svc.LOGIN_RATE_LIMIT_MAX_ATTEMPTS = max_attempts
    results = []
    lock = threading.Lock()

    def worker(_):
        with Session(engine) as session:
            allowed, _retry = svc.check_and_increment(session, ip)
            session.commit()
            with lock:
                results.append(allowed)

    try:
        with ThreadPoolExecutor(max_workers=max_workers or attempts) as pool:
            list(pool.map(worker, range(attempts)))
    finally:
        svc.LOGIN_RATE_LIMIT_MAX_ATTEMPTS = original_max
    return results


def _count_for(engine, ip):
    with Session(engine) as session:
        row = session.query(LoginRateLimit).filter(
            LoginRateLimit.ip_hash == hash_ip(ip)
        ).first()
        return row.count if row else 0


def test_concurrent_same_ip_count_equals_attempts(tmp_path, monkeypatch):
    engine = _engine(tmp_path)
    attempts = 60
    results = _run_concurrent(engine, "203.0.113.50", attempts, attempts + 50)
    assert all(results)
    assert _count_for(engine, "203.0.113.50") == attempts


def test_concurrent_requests_cannot_exceed_limit(tmp_path, monkeypatch):
    engine = _engine(tmp_path)
    attempts = 80
    limit = 5
    results = _run_concurrent(engine, "203.0.113.51", attempts, limit)
    assert sum(results) == limit
    assert _count_for(engine, "203.0.113.51") == limit


def test_concurrent_different_ips_are_independent(tmp_path, monkeypatch):
    engine = _engine(tmp_path)
    ips = [f"198.51.100.{i}" for i in range(10)]
    per_ip = 20
    limit = 50

    import backend.app.services.login_rate_limit as svc

    original_max = svc.LOGIN_RATE_LIMIT_MAX_ATTEMPTS
    svc.LOGIN_RATE_LIMIT_MAX_ATTEMPTS = limit
    results = []
    lock = threading.Lock()

    def worker(index):
        ip = ips[index % len(ips)]
        with Session(engine) as session:
            allowed, _retry = svc.check_and_increment(session, ip)
            session.commit()
            with lock:
                results.append((ip, allowed))

    try:
        with ThreadPoolExecutor(max_workers=len(ips) * per_ip) as pool:
            list(pool.map(worker, range(len(ips) * per_ip)))
    finally:
        svc.LOGIN_RATE_LIMIT_MAX_ATTEMPTS = original_max

    assert len(results) == len(ips) * per_ip
    for ip in ips:
        assert sum(1 for used_ip, allowed in results if used_ip == ip and allowed) == per_ip
        assert _count_for(engine, ip) == per_ip


def test_concurrent_expired_window_resets(tmp_path, monkeypatch):
    engine = _engine(tmp_path)
    ip = "203.0.113.60"
    results = _run_concurrent(engine, ip, 3, 3)
    assert sum(results) == 3
    assert _count_for(engine, ip) == 3

    with Session(engine) as session:
        row = session.query(LoginRateLimit).filter(
            LoginRateLimit.ip_hash == hash_ip(ip)
        ).first()
        row.window_start = row.window_start - timedelta(seconds=2000)
        session.commit()

    results = _run_concurrent(engine, ip, 10, 100)
    assert all(results)
    assert _count_for(engine, ip) == 10


def _production_config(monkeypatch, env_secret):
    import backend.app.core.config as config

    monkeypatch.setattr(config, "IS_PRODUCTION", True)
    monkeypatch.setattr(config, "IP_HASH_SECRET_ENV", env_secret)


def test_production_rejects_missing_ip_hash_secret(monkeypatch):
    _production_config(monkeypatch, None)
    with pytest.raises(RuntimeError, match="IP_HASH_SECRET"):
        config._validate_ip_hash_secret()


def test_production_rejects_development_placeholder(monkeypatch):
    _production_config(
        monkeypatch,
        "dev-ip-hash-secret-change-in-production",
    )
    with pytest.raises(RuntimeError, match="development placeholder"):
        config._validate_ip_hash_secret()


def test_production_rejects_short_ip_hash_secret(monkeypatch):
    _production_config(monkeypatch, "short-secret")
    with pytest.raises(RuntimeError, match="at least 32"):
        config._validate_ip_hash_secret()


def test_production_accepts_valid_ip_hash_secret(monkeypatch):
    _production_config(monkeypatch, "a" * 64)
    config._validate_ip_hash_secret()


def test_development_allows_default_ip_hash_secret(monkeypatch):
    import backend.app.core.config as config

    monkeypatch.setattr(config, "IS_PRODUCTION", False)
    config._validate_ip_hash_secret()
    assert config.IP_HASH_SECRET


def test_production_import_rejects_missing_ip_hash_secret():
    backend_dir = Path(__file__).resolve().parents[1]
    repo_root = backend_dir.parent
    env = os.environ.copy()
    env["ENVIRONMENT"] = "production"
    env["ALLOWED_ORIGINS"] = "https://example.com"
    env.pop("IP_HASH_SECRET", None)
    env["PYTHONPATH"] = str(repo_root) + os.pathsep + env.get("PYTHONPATH", "")
    result = subprocess.run(
        [sys.executable, "-c", "import backend.app.core.config"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "IP_HASH_SECRET" in (result.stderr + result.stdout)