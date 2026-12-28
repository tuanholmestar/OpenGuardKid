"""Tests for SQLAlchemy models."""

import pytest
from datetime import datetime, timezone
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from backend.app.core.database import Base
from backend.app.models import (
    Parent, Child, Device, Policy, Event, AuditLog, PairingCode, AccessRequest,
    UTCDateTime, utc_now
)
import backend.app.models  # ensure all models are registered


@pytest.fixture
def engine():
    """Create an in-memory SQLite engine for testing."""
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def set_sqlite_pragma(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    Base.metadata.create_all(eng)
    return eng


@pytest.fixture
def db_session(engine):
    """Create a database session for testing."""
    with Session(engine) as session:
        yield session


class TestPolicyJSONDefaults:
    """Test Policy JSON field defaults."""

    def test_policy_creation_without_json_fields(self, db_session):
        """Policy can be created without explicitly passing JSON fields."""
        parent = Parent(
            id="parent-1",
            email="test@example.com",
            password_hash="hash",
            full_name="Test Parent",
        )
        db_session.add(parent)
        db_session.flush()

        child = Child(
            id="child-1",
            parent_id=parent.id,
            name="Test Child",
        )
        db_session.add(child)
        db_session.flush()

        policy = Policy(
            id="policy-1",
            child_id=child.id,
            name="Test Policy",
            version=1,
            is_active=True,
            weekday_limit_min=90,
            weekend_limit_min=150,
        )
        db_session.add(policy)
        db_session.commit()

        # Verify defaults are empty dict/list
        assert policy.group_limits_json == {}
        assert policy.schedule_matrix_json == []
        assert policy.app_rules_json == []
        assert policy.blocked_web_categories_json == []

    def test_policy_json_fields_are_independent(self, db_session):
        """Each Policy instance gets its own default dict/list, not shared."""
        parent = Parent(
            id="parent-2",
            email="test2@example.com",
            password_hash="hash",
            full_name="Test Parent 2",
        )
        db_session.add(parent)
        db_session.flush()

        child = Child(
            id="child-2",
            parent_id=parent.id,
            name="Test Child 2",
        )
        db_session.add(child)
        db_session.flush()

        policy1 = Policy(
            id="policy-2a",
            child_id=child.id,
            name="Policy 1",
            version=1,
            is_active=True,
            weekday_limit_min=90,
            weekend_limit_min=150,
        )
        policy2 = Policy(
            id="policy-2b",
            child_id=child.id,
            name="Policy 2",
            version=2,
            is_active=False,
            weekday_limit_min=90,
            weekend_limit_min=150,
        )
        db_session.add_all([policy1, policy2])
        db_session.commit()

        # Modify one policy's JSON
        policy1.group_limits_json["study_unlimited"] = True
        policy1.app_rules_json.append({"id": "rule-1"})

        # Other policy should be unaffected
        assert policy2.group_limits_json == {}
        assert policy2.app_rules_json == []


class TestPolicyJSONValidation:
    """Test Policy JSON field validators."""

    def test_validate_group_limits_json_valid(self, db_session):
        """Valid group_limits_json passes validation."""
        parent = Parent(id="p3", email="p3@test.com", password_hash="h", full_name="P3")
        child = Child(id="c3", parent_id=parent.id, name="C3")
        db_session.add_all([parent, child])
        db_session.flush()

        policy = Policy(
            id="pol3", child_id=child.id, name="P3", version=1, is_active=True,
            weekday_limit_min=90, weekend_limit_min=150,
            group_limits_json={
                "study_unlimited": False,
                "study_min": 60,
                "games_min": 30,
                "entertainment_min": 30,
            },
        )
        db_session.add(policy)
        db_session.commit()

    def test_validate_group_limits_json_invalid_missing_keys(self, db_session):
        """Invalid group_limits_json (missing required keys) raises error."""
        parent = Parent(id="p4", email="p4@test.com", password_hash="h", full_name="P4")
        child = Child(id="c4", parent_id=parent.id, name="C4")
        db_session.add_all([parent, child])
        db_session.flush()

        with pytest.raises(ValueError):
            Policy(
                id="pol4", child_id=child.id, name="P4", version=1, is_active=True,
                weekday_limit_min=90, weekend_limit_min=150,
                group_limits_json={"study_unlimited": False},  # missing keys
            )

    def test_validate_schedule_matrix_json_valid(self, db_session):
        """Valid 7x48 schedule matrix passes."""
        parent = Parent(id="p5", email="p5@test.com", password_hash="h", full_name="P5")
        child = Child(id="c5", parent_id=parent.id, name="C5")
        db_session.add_all([parent, child])
        db_session.flush()

        matrix = [[0] * 48 for _ in range(7)]
        policy = Policy(
            id="pol5", child_id=child.id, name="P5", version=1, is_active=True,
            weekday_limit_min=90, weekend_limit_min=150,
            schedule_matrix_json=matrix,
        )
        db_session.add(policy)
        db_session.commit()

    def test_validate_schedule_matrix_json_invalid_dimensions(self, db_session):
        """Invalid schedule matrix dimensions raise error."""
        parent = Parent(id="p6", email="p6@test.com", password_hash="h", full_name="P6")
        child = Child(id="c6", parent_id=parent.id, name="C6")
        db_session.add_all([parent, child])
        db_session.flush()

        with pytest.raises(ValueError):
            Policy(
                id="pol6", child_id=child.id, name="P6", version=1, is_active=True,
                weekday_limit_min=90, weekend_limit_min=150,
                schedule_matrix_json=[[0] * 48 for _ in range(6)],  # only 6 days
            )

    def test_validate_app_rules_json_valid(self, db_session):
        """Valid app rules pass validation."""
        parent = Parent(id="p7", email="p7@test.com", password_hash="h", full_name="P7")
        child = Child(id="c7", parent_id=parent.id, name="C7")
        db_session.add_all([parent, child])
        db_session.flush()

        policy = Policy(
            id="pol7", child_id=child.id, name="P7", version=1, is_active=True,
            weekday_limit_min=90, weekend_limit_min=150,
            app_rules_json=[{
                "id": "rule-1",
                "name": "Chrome",
                "process_name": "chrome.exe",
                "sha256": "a" * 64,
                "group": "study",
                "blocked": False,
            }],
        )
        db_session.add(policy)
        db_session.commit()

    def test_validate_blocked_web_categories_json_valid(self, db_session):
        """Valid blocked web categories pass."""
        parent = Parent(id="p8", email="p8@test.com", password_hash="h", full_name="P8")
        child = Child(id="c8", parent_id=parent.id, name="C8")
        db_session.add_all([parent, child])
        db_session.flush()

        policy = Policy(
            id="pol8", child_id=child.id, name="P8", version=1, is_active=True,
            weekday_limit_min=90, weekend_limit_min=150,
            blocked_web_categories_json=["adult", "gambling"],
        )
        db_session.add(policy)
        db_session.commit()

    def test_validate_blocked_web_categories_json_rejects_urls(self, db_session):
        """Blocked web categories reject full URLs."""
        parent = Parent(id="p9", email="p9@test.com", password_hash="h", full_name="P9")
        child = Child(id="c9", parent_id=parent.id, name="C9")
        db_session.add_all([parent, child])
        db_session.flush()

        with pytest.raises(ValueError):
            Policy(
                id="pol9", child_id=child.id, name="P9", version=1, is_active=True,
                weekday_limit_min=90, weekend_limit_min=150,
                blocked_web_categories_json=["https://example.com"],  # URL not allowed
            )


class TestPolicyPartialUniqueIndex:
    """Test partial unique index: one active policy per child."""

    def test_only_one_active_policy_per_child(self, db_session):
        """Only one active policy allowed per child."""
        parent = Parent(id="p10", email="p10@test.com", password_hash="h", full_name="P10")
        child = Child(id="c10", parent_id=parent.id, name="C10")
        db_session.add_all([parent, child])
        db_session.flush()

        policy1 = Policy(
            id="pol10a", child_id=child.id, name="Active 1", version=1, is_active=True,
            weekday_limit_min=90, weekend_limit_min=150,
        )
        policy2 = Policy(
            id="pol10b", child_id=child.id, name="Active 2", version=2, is_active=True,
            weekday_limit_min=90, weekend_limit_min=150,
        )
        db_session.add(policy1)
        db_session.commit()

        # Second active policy should fail
        db_session.add(policy2)
        with pytest.raises(IntegrityError):
            db_session.commit()

    def test_multiple_inactive_policies_allowed(self, db_session):
        """Multiple inactive policies allowed for same child."""
        parent = Parent(id="p11", email="p11@test.com", password_hash="h", full_name="P11")
        child = Child(id="c11", parent_id=parent.id, name="C11")
        db_session.add_all([parent, child])
        db_session.flush()

        policy1 = Policy(
            id="pol11a", child_id=child.id, name="Inactive 1", version=1, is_active=False,
            weekday_limit_min=90, weekend_limit_min=150,
        )
        policy2 = Policy(
            id="pol11b", child_id=child.id, name="Inactive 2", version=2, is_active=False,
            weekday_limit_min=90, weekend_limit_min=150,
        )
        db_session.add_all([policy1, policy2])
        db_session.commit()  # Should succeed


class TestEventSubjectPrivacy:
    """Test Event.subject validation rejects full URLs."""

    VALID_SUBJECTS = [
        "Chrome",
        "Visual Studio Code",
        "AC/DC",
        "C++",
        "google.com",
        "sub.domain.com",
        "api.example.org",
        "my-app",
        "App Name With Spaces",
    ]

    INVALID_SUBJECTS = [
        "https://google.com",
        "http://example.com",
        "google.com/search",
        "google.com?q=test",
        "google.com#section",
        "sub.domain.com/path",
        "example.com?query=1",
        "site.org#fragment",
        "ftp://files.example.com",
    ]

    @pytest.fixture
    def setup_event_deps(self, db_session):
        """Create parent, child, device, policy for event tests."""
        parent = Parent(id="pe", email="pe@test.com", password_hash="h", full_name="PE")
        child = Child(id="ce", parent_id=parent.id, name="CE")
        device = Device(
            id="de", child_id=child.id, name="Test Device",
            device_token_hash="hash123",
        )
        policy = Policy(
            id="pole", child_id=child.id, name="Policy E", version=1, is_active=True,
            weekday_limit_min=90, weekend_limit_min=150,
        )
        db_session.add_all([parent, child, device, policy])
        db_session.commit()
        return {"child_id": child.id, "device_id": device.id, "policy_id": policy.id}

    @pytest.mark.parametrize("subject", VALID_SUBJECTS)
    def test_valid_subjects(self, db_session, setup_event_deps, subject):
        """Valid subjects (app names, bare domains) are accepted."""
        deps = setup_event_deps
        event = Event(
            ts=utc_now(),
            device_id=deps["device_id"],
            child_id=deps["child_id"],
            type="app_start",
            subject=subject,
            duration_sec=0,
            policy_id=deps["policy_id"],
        )
        db_session.add(event)
        db_session.commit()

    @pytest.mark.parametrize("subject", INVALID_SUBJECTS)
    def test_invalid_subjects(self, db_session, setup_event_deps, subject):
        """Invalid subjects (full URLs) are rejected."""
        deps = setup_event_deps
        with pytest.raises(ValueError):
            Event(
                ts=utc_now(),
                device_id=deps["device_id"],
                child_id=deps["child_id"],
                type="domain_query",
                subject=subject,
                duration_sec=0,
                policy_id=deps["policy_id"],
            )


class TestUTCDateTime:
    """Test UTCDateTime type behavior."""

    def test_utc_now_returns_aware_datetime(self):
        """utc_now returns timezone-aware UTC datetime."""
        now = utc_now()
        assert now.tzinfo is not None
        assert now.utcoffset() is not None
        assert now.utcoffset().total_seconds() == 0

    def test_rejects_naive_datetime(self, db_session):
        """UTCDateTime rejects naive datetime on insert."""
        parent = Parent(id="p_utc", email="utc@test.com", password_hash="h", full_name="UTC")
        db_session.add(parent)
        db_session.flush()

        child = Child(id="c_utc", parent_id=parent.id, name="UTC Child")
        db_session.add(child)
        db_session.flush()

        # Naive datetime should be rejected by UTCDateTime validator
        from backend.app.models.types import UTCDateTime as UTCType
        utc_type = UTCType()
        with pytest.raises(ValueError):
            utc_type.process_bind_param(datetime.now(), None)

    def test_accepts_aware_utc(self, db_session):
        """UTCDateTime accepts timezone-aware UTC datetime."""
        from backend.app.models.types import UTCDateTime as UTCType
        utc_type = UTCType()
        aware_utc = datetime.now(timezone.utc)
        result = utc_type.process_bind_param(aware_utc, None)
        assert result.tzinfo is not None
        assert result.utcoffset().total_seconds() == 0

    def test_normalizes_to_utc(self, db_session):
        """UTCDateTime normalizes non-UTC timezone to UTC."""
        from backend.app.models.types import UTCDateTime as UTCType
        utc_type = UTCType()
        # Create a datetime in a different timezone
        from datetime import timedelta
        tz_plus_2 = timezone(timedelta(hours=2))
        dt_plus_2 = datetime(2024, 1, 1, 12, 0, 0, tzinfo=tz_plus_2)
        result = utc_type.process_bind_param(dt_plus_2, None)
        # Should be normalized to UTC (10:00 UTC)
        assert result.hour == 10
        assert result.tzinfo == timezone.utc


class TestForeignKeyCascade:
    """Test ForeignKey cascade and SET NULL behaviors."""

    def test_delete_parent_cascades_child(self, db_session):
        """Deleting Parent cascades to Child."""
        parent = Parent(id="p_fk1", email="fk1@test.com", password_hash="h", full_name="FK1")
        child = Child(id="c_fk1", parent_id=parent.id, name="Child FK1")
        db_session.add_all([parent, child])
        db_session.commit()

        db_session.delete(parent)
        db_session.commit()

        # Child should be deleted
        assert db_session.get(Child, "c_fk1") is None

    def test_delete_parent_sets_null_audit_log(self, db_session):
        """Deleting Parent sets AuditLog.parent_id to NULL."""
        parent = Parent(id="p_fk2", email="fk2@test.com", password_hash="h", full_name="FK2")
        audit = AuditLog(
            parent_id=parent.id,
            actor="test",
            action="test_action",
        )
        db_session.add_all([parent, audit])
        db_session.commit()

        db_session.delete(parent)
        db_session.commit()

        # AuditLog should remain with parent_id = NULL
        audit_refreshed = db_session.get(AuditLog, audit.id)
        assert audit_refreshed is not None
        assert audit_refreshed.parent_id is None

    def test_delete_child_cascades_devices_events_policies(self, db_session):
        """Deleting Child cascades to Device, Event, Policy, PairingCode, AccessRequest."""
        parent = Parent(id="p_fk3", email="fk3@test.com", password_hash="h", full_name="FK3")
        child = Child(id="c_fk3", parent_id=parent.id, name="Child FK3")
        device = Device(id="d_fk3", child_id=child.id, name="Device", device_token_hash="hash")
        policy = Policy(
            id="pol_fk3", child_id=child.id, name="Policy", version=1, is_active=True,
            weekday_limit_min=90, weekend_limit_min=150,
        )
        event = Event(
            ts=utc_now(), device_id=device.id, child_id=child.id,
            type="app_start", subject="Chrome", duration_sec=0, policy_id=policy.id,
        )
        pairing = PairingCode(
            parent_id=parent.id, child_id=child.id, code_hash="hash",
            device_name="Device", expires_at=utc_now(),
        )
        access_req = AccessRequest(
            id="ar_fk3", child_id=child.id, device_id=device.id,
            request_type="extra_time", requested_value="30", reason="test",
        )
        db_session.add_all([parent, child, device, policy, event, pairing, access_req])
        db_session.commit()

        db_session.delete(child)
        db_session.commit()

        # All related records should be deleted
        assert db_session.get(Child, "c_fk3") is None
        assert db_session.get(Device, "d_fk3") is None
        assert db_session.get(Policy, "pol_fk3") is None
        assert db_session.get(Event, event.id) is None
        assert db_session.get(PairingCode, pairing.id) is None
        assert db_session.get(AccessRequest, "ar_fk3") is None

    def test_delete_policy_restrict_on_event(self, db_session):
        """Deleting Policy with existing Event raises error (RESTRICT)."""
        parent = Parent(id="p_fk4", email="fk4@test.com", password_hash="h", full_name="FK4")
        child = Child(id="c_fk4", parent_id=parent.id, name="Child FK4")
        device = Device(id="d_fk4", child_id=child.id, name="Device", device_token_hash="hash")
        policy = Policy(
            id="pol_fk4", child_id=child.id, name="Policy", version=1, is_active=True,
            weekday_limit_min=90, weekend_limit_min=150,
        )
        event = Event(
            ts=utc_now(), device_id=device.id, child_id=child.id,
            type="app_start", subject="Chrome", duration_sec=0, policy_id=policy.id,
        )
        db_session.add_all([parent, child, device, policy, event])
        db_session.commit()

        db_session.delete(policy)
        with pytest.raises(IntegrityError):
            db_session.commit()


class TestAuditLogChildSoftReference:
    """Test AuditLog.child_id is soft reference (preserved on Child delete)."""

    def test_audit_log_child_id_preserved_on_child_delete(self, db_session):
        """AuditLog.child_id remains after Child is deleted."""
        parent = Parent(id="p_audit", email="audit@test.com", password_hash="h", full_name="Audit")
        child = Child(id="c_audit", parent_id=parent.id, name="Audit Child")
        audit = AuditLog(
            parent_id=parent.id,
            child_id=child.id,  # soft reference
            actor="test",
            action="delete_child",
        )
        db_session.add_all([parent, child, audit])
        db_session.commit()

        db_session.delete(child)
        db_session.commit()

        # AuditLog should still have child_id
        audit_refreshed = db_session.get(AuditLog, audit.id)
        assert audit_refreshed is not None
        assert audit_refreshed.child_id == "c_audit"


class TestModelImportsAndMetadata:
    """Test all models import correctly and metadata is populated."""

    def test_rbac_roles_and_child_view_scope(self, db_session):
        parent = Parent(
            id="rbac-parent",
            email="rbac-parent@example.com",
            password_hash="hash",
            full_name="RBAC Parent",
            role="parent",
        )
        child_view = Parent(
            id="rbac-child",
            email="rbac-child@example.com",
            password_hash="hash",
            full_name="Child View",
            role="child-view",
            child_view_child_id="child-a",
        )
        admin = Parent(
            id="rbac-admin",
            email="rbac-admin@example.com",
            password_hash="hash",
            full_name="Admin",
            role="admin",
        )
        db_session.add_all([parent, child_view, admin])
        db_session.commit()

        assert db_session.get(Parent, "rbac-child").child_view_child_id == "child-a"
        assert db_session.get(Parent, "rbac-admin").role == "admin"

    def test_all_models_imported(self):
        """All 8 models are importable from backend.app.models."""
        from backend.app.models import (
            Parent, Child, Device, Policy, Event, AuditLog, PairingCode, AccessRequest,
            UTCDateTime, utc_now, EVENT_TYPES
        )
        assert Parent is not None
        assert Child is not None
        assert Device is not None
        assert Policy is not None
        assert Event is not None
        assert AuditLog is not None
        assert PairingCode is not None
        assert AccessRequest is not None
        assert UTCDateTime is not None
        assert utc_now is not None
        assert EVENT_TYPES is not None

    def test_base_metadata_has_10_tables(self):
        """Base.metadata contains all tables (including sessions, commands, and login_rate_limits)."""
        import backend.app.models
        from backend.app.core.database import Base
        tables = set(Base.metadata.tables.keys())
        expected = {
            "parents", "children", "devices", "policies",
            "events", "audit_logs", "pairing_codes", "access_requests",
            "sessions", "commands", "login_rate_limits",
            "app_groups", "app_group_items", "reward_tasks",
        }
        assert tables == expected

    def test_event_types_constant(self):
        """EVENT_TYPES constant has expected values."""
        from backend.app.models import EVENT_TYPES
        expected = {
            "app_start", "app_stop", "domain_query",
            "blocked_app", "blocked_domain", "quota_warning",
            "locked", "unlock_request", "override_granted"
        }
        assert set(EVENT_TYPES) == expected


class TestSessionModel:
    """Test Session model schema."""

    def test_session_model_exists(self):
        """Session model is registered."""
        from backend.app.core.database import Base
        assert "sessions" in Base.metadata.tables

    def test_session_columns(self):
        """Session table has expected columns."""
        from backend.app.core.database import Base
        session_table = Base.metadata.tables["sessions"]
        cols = {c.name for c in session_table.columns}
        expected = {
            "id", "user_id", "session_token_hash", "csrf_token_hash",
            "revoked", "created_at", "expires_at"
        }
        assert cols == expected

    def test_session_foreign_key(self, db_session):
        """Session has FK to parents with CASCADE."""
        from sqlalchemy import inspect
        engine = db_session.get_bind()
        inspector = inspect(engine)
        fks = inspector.get_foreign_keys("sessions")
        assert len(fks) == 1
        fk = fks[0]
        assert fk["constrained_columns"] == ["user_id"]
        assert fk["referred_table"] == "parents"
        assert fk["options"].get("ondelete") == "CASCADE"

    def test_session_indexes(self, db_session):
        """Session has expected indexes."""
        from sqlalchemy import inspect
        engine = db_session.get_bind()
        inspector = inspect(engine)
        indexes = {idx["name"] for idx in inspector.get_indexes("sessions")}
        # Check for expected indexes (names may vary by dialect)
        assert any("ix_sessions_user_id" in idx for idx in indexes)
        assert any("ix_sessions_expires_at" in idx for idx in indexes)

    def test_session_check_constraint(self, db_session):
        """Session has expires_at > created_at check."""
        from sqlalchemy import inspect
        engine = db_session.get_bind()
        inspector = inspect(engine)
        checks = inspector.get_check_constraints("sessions")
        check_names = {c["name"] for c in checks}
        assert "ck_sessions_expires_after_created" in check_names

    def test_session_revoked_default(self):
        """Session.revoked defaults to False."""
        from backend.app.models import Session as SessionModel
        import inspect as pyinspect
        # Check default on column
        revoked_col = SessionModel.__table__.columns["revoked"]
        assert revoked_col.default is not None or revoked_col.server_default is not None