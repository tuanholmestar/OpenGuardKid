"""Shared pytest fixtures for OpenGuard Kids backend tests."""

import base64
import os
import tempfile
from pathlib import Path
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from fastapi.testclient import TestClient

# Task A: AES-GCM tests require a key. Provide a deterministic test key so the
# full suite runs without external configuration. Production must supply its own
# via OGK_AES_GCM_KEY; the app never falls back to plaintext when the key is absent.
os.environ.setdefault(
    "OGK_AES_GCM_KEY",
    base64.urlsafe_b64encode(b"0123456789abcdef0123456789abcdef").decode("ascii"),
)
# Deterministic blind-index key so encrypted event subjects can be grouped in tests.
os.environ.setdefault("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", "b" * 32)

from backend.app.core.database import Base, get_db
from backend.app.main import app
import backend.app.models  # ensure all models are registered


@pytest.fixture(scope="function")
def temp_db_path():
    """Create a temporary SQLite database file path."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_path = f.name
    yield temp_path
    # Cleanup after test
    Path(temp_path).unlink(missing_ok=True)


@pytest.fixture(scope="function")
def engine(temp_db_path):
    """Create a SQLite engine for testing using a temporary file."""
    db_url = f"sqlite:///{temp_db_path}"
    eng = create_engine(db_url, connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def set_sqlite_pragma(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
        finally:
            cursor.close()

    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture(scope="function")
def db_session(engine):
    """Create a database session for testing."""
    with Session(engine) as session:
        yield session


@pytest.fixture(scope="function")
def client(db_session):
    """Create a FastAPI TestClient with database dependency override."""

    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture(scope="function")
def test_parent(db_session):
    """Create a test parent."""
    from backend.app.models import Parent
    parent = Parent(
        id="test-parent-1",
        email="test@example.com",
        password_hash="hashed_password",
        full_name="Test Parent",
    )
    db_session.add(parent)
    db_session.commit()
    db_session.refresh(parent)
    return parent


@pytest.fixture(scope="function")
def test_child(db_session, test_parent):
    """Create a test child."""
    from backend.app.models import Child
    child = Child(
        id="test-child-1",
        parent_id=test_parent.id,
        name="Test Child",
        age=10,
    )
    db_session.add(child)
    db_session.commit()
    db_session.refresh(child)
    return child


@pytest.fixture(scope="function")
def test_device(db_session, test_child):
    """Create a test device."""
    from backend.app.models import Device
    device = Device(
        id="test-device-1",
        child_id=test_child.id,
        name="Test Device",
        device_token_hash="test_token_hash_123",
    )
    db_session.add(device)
    db_session.commit()
    db_session.refresh(device)
    return device


@pytest.fixture(scope="function")
def test_policy(db_session, test_child):
    """Create a test policy."""
    from backend.app.models import Policy
    policy = Policy(
        id="test-policy-1",
        child_id=test_child.id,
        name="Test Policy",
        version=1,
        is_active=True,
        weekday_limit_min=90,
        weekend_limit_min=150,
    )
    db_session.add(policy)
    db_session.commit()
    db_session.refresh(policy)
    return policy


@pytest.fixture(scope="function")
def test_event(db_session, test_child, test_device, test_policy):
    """Create a test event."""
    from backend.app.models import Event, utc_now
    event = Event(
        ts=utc_now(),
        device_id=test_device.id,
        child_id=test_child.id,
        type="app_start",
        subject="Chrome",
        duration_sec=0,
        policy_id=test_policy.id,
    )
    db_session.add(event)
    db_session.commit()
    db_session.refresh(event)
    return event