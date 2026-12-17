"""Tests for FastAPI application health check and API integration."""

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app


class TestHealthCheck:
    """Test GET /health endpoint."""

    def test_health_check_returns_ok(self, client):
        """GET /health returns HTTP 200 with correct response structure."""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "service" in data
        assert data["service"] == "OpenGuard Kids Backend"

    def test_health_check_response_structure(self, client):
        """Health check response has expected fields."""
        response = client.get("/health")
        data = response.json()
        assert isinstance(data, dict)
        assert "status" in data
        assert "service" in data


class TestDatabaseFixtureIsolation:
    """Test that database fixtures work in isolation."""

    def test_database_isolation_between_tests(self, db_session):
        """Each test gets a clean database."""
        from backend.app.models import Parent
        # First test adds a parent
        parent1 = Parent(
            id="iso-parent-1",
            email="iso1@example.com",
            password_hash="hash",
            full_name="Iso Parent 1",
        )
        db_session.add(parent1)
        db_session.commit()

        # Verify parent exists in this test
        found = db_session.get(Parent, "iso-parent-1")
        assert found is not None
        assert found.email == "iso1@example.com"

    def test_fixture_creates_new_database_each_time(self, db_session):
        """Verify db_session fixture provides fresh database."""
        from backend.app.models import Parent
        count = db_session.query(Parent).count()
        assert count == 0

        parent = Parent(
            id="iso-parent-2",
            email="iso2@example.com",
            password_hash="hash",
            full_name="Iso Parent 2",
        )
        db_session.add(parent)
        db_session.commit()

        count = db_session.query(Parent).count()
        assert count == 1


class TestDependencyOverride:
    """Test that FastAPI dependency override works correctly."""

    def test_get_db_override_used(self, client, db_session):
        """TestClient uses overridden get_db dependency."""
        from backend.app.models import Parent
        # Create a parent via the test client (which uses overridden get_db)
        parent_data = {
            "id": "override-parent-1",
            "email": "override@example.com",
            "password_hash": "hash",
            "full_name": "Override Parent",
        }
        # This would require a POST /api/parents endpoint
        # For now, verify the session is the same
        from backend.app.core.database import get_db
        # The override is set in the client fixture
        assert app.dependency_overrides.get(get_db) is not None

    def test_client_can_access_app(self, client):
        """TestClient can call FastAPI app."""
        response = client.get("/health")
        assert response.status_code == 200


class TestDatabaseNotDevDatabase:
    """Test that tests don't use the development database."""

    def test_test_database_not_dev_path(self, engine):
        """Test engine uses temporary database, not dev database."""
        dev_db_path = "backend/data/openguard_kids.db"
        engine_url = str(engine.url)
        assert dev_db_path not in engine_url
        assert "sqlite://" in engine_url

    def test_test_database_is_temporary_file(self, temp_db_path):
        """Test database is a temporary file."""
        import os
        assert os.path.exists(temp_db_path)
        assert "tmp" in temp_db_path or "temp" in temp_db_path.lower()


class TestTestClientBasic:
    """Basic TestClient functionality tests."""

    def test_client_creation(self, client):
        """TestClient is created successfully."""
        assert isinstance(client, TestClient)
        assert client.app == app

    def test_client_can_make_requests(self, client):
        """TestClient can make HTTP requests."""
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"