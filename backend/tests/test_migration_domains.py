"""Migration validation for the policy domain columns (Phase 5.3, Task C).

Runs against a throwaway SQLite file (tmp_path) only — never a real/user DB.
Covers: upgrade from the pre-domain schema, legacy data preservation, domain
column defaults, creating/reading a policy with domains, destructive downgrade
(domain data dropped), and re-upgrade.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

BACKEND_DIR = Path(__file__).resolve().parents[1]  # backend/
INI = BACKEND_DIR / "alembic.ini"
PRE_DOMAIN_REV = "e5f6a7b8c9d0"  # parent of the domain migration
HEAD_REV = "head"


def _url(db_path: Path) -> str:
    return "sqlite:///" + str(db_path).replace("\\", "/")


def _cfg(db_path: Path) -> Config:
    cfg = Config(str(INI))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", _url(db_path))
    return cfg


def _engine(db_path: Path):
    return sa.create_engine(_url(db_path))


def _json(value):
    return json.loads(value) if isinstance(value, str) else value


def _value_for(col, policy_id, child_id, blocked, allowed):
    name = col.name
    if name == "id":
        return policy_id
    if name == "child_id":
        return child_id
    if name == "name":
        return "Policy"
    if name == "version":
        return 1
    if name == "is_active":
        return True
    if name == "weekday_limit_min":
        return 60
    if name == "weekend_limit_min":
        return 120
    if name == "safe_search_enabled":
        return True
    if name == "created_by_parent_id":
        return None
    if name in ("created_at", "updated_at"):
        return datetime.now(timezone.utc)
    if name == "group_limits_json":
        return {"study_unlimited": True, "study_min": 0, "games_min": 60, "entertainment_min": 30}
    if name == "schedule_matrix_json":
        return [[1] * 48 for _ in range(7)]
    if name == "app_rules_json":
        return []
    if name == "blocked_web_categories_json":
        return []
    if name == "blocked_domains_json":
        return list(blocked or [])
    if name == "allowed_domains_json":
        return list(allowed or [])
    # Fallback by type for any unhandled column.
    if isinstance(col.type, sa.JSON):
        return []
    if isinstance(col.type, sa.Boolean):
        return True
    if isinstance(col.type, sa.Integer):
        return 1
    if isinstance(col.type, sa.String):
        return "x"
    return None


def _insert_policy(engine, policy_id, child_id, blocked=None, allowed=None, name="Policy", version=1):
    meta = sa.MetaData()
    meta.reflect(bind=engine, only=["policies"])
    table = meta.tables["policies"]
    values = {
        col.name: _value_for(col, policy_id, child_id, blocked, allowed)
        for col in table.columns
    }
    values["name"] = name
    values["version"] = version
    with engine.begin() as conn:
        conn.execute(table.insert(), values)


def _columns(engine) -> set:
    return {c["name"] for c in sa.inspect(engine).get_columns("policies")}


def test_upgrade_preserves_legacy_policy_and_defaults_domains(tmp_path):
    db = tmp_path / "migration_up.db"
    cfg = _cfg(db)

    # 1-2. Upgrade to the schema BEFORE the domain migration, then insert a legacy policy.
    command.upgrade(cfg, PRE_DOMAIN_REV)
    engine = _engine(db)
    assert "blocked_domains_json" not in _columns(engine)
    _insert_policy(engine, "legacy-1", "legacy-child", name="Legacy Policy", version=1)
    engine.dispose()

    # 3. Upgrade to head: adds the two domain columns with server_default '[]'.
    command.upgrade(cfg, HEAD_REV)
    engine = _engine(db)
    cols = _columns(engine)
    assert "blocked_domains_json" in cols and "allowed_domains_json" in cols

    # 4. Legacy policy still readable with its original data intact.
    with engine.connect() as conn:
        legacy = conn.execute(
            sa.text(
                "SELECT id, name, version, weekday_limit_min, weekend_limit_min, "
                "blocked_domains_json, allowed_domains_json FROM policies WHERE id='legacy-1'"
            )
        ).mappings().one()
    assert legacy["id"] == "legacy-1"
    assert legacy["name"] == "Legacy Policy"
    assert legacy["version"] == 1
    assert legacy["weekday_limit_min"] == 60
    assert legacy["weekend_limit_min"] == 120
    # 5. Existing rows get the '[]' default for the new domain columns.
    assert _json(legacy["blocked_domains_json"]) == []
    assert _json(legacy["allowed_domains_json"]) == []

    # 6. Create a new policy WITH domains and read them back.
    _insert_policy(
        engine, "new-1", "legacy-child-new",
        blocked=["newblock.com"], allowed=["newallow.com"], name="New Policy", version=2,
    )
    with engine.connect() as conn:
        new = conn.execute(
            sa.text("SELECT blocked_domains_json, allowed_domains_json FROM policies WHERE id='new-1'")
        ).mappings().one()
    assert _json(new["blocked_domains_json"]) == ["newblock.com"]
    assert _json(new["allowed_domains_json"]) == ["newallow.com"]
    engine.dispose()


def test_downgrade_drops_domain_columns_and_data_then_reupgrade(tmp_path):
    db = tmp_path / "migration_down.db"
    cfg = _cfg(db)

    # Start at head with a policy that carries domain data.
    command.upgrade(cfg, HEAD_REV)
    engine = _engine(db)
    _insert_policy(engine, "withdom-1", "legacy-child", blocked=["dropme.com"], allowed=[], name="WithDomains", version=1)
    engine.dispose()

    # Downgrade to the policy-domain migration revision: this drops both
    # domain columns (DESTRUCTIVE to domain data). Newer refresh-token/RBAC
    # migrations must remain separate from this legacy domain rollback.
    command.downgrade(cfg, "e5f6a7b8c9d0")
    engine = _engine(db)
    cols = _columns(engine)
    assert "blocked_domains_json" not in cols
    assert "allowed_domains_json" not in cols
    # The row itself survives (scalar columns), but domain columns/data are gone.
    with engine.connect() as conn:
        row = conn.execute(sa.text("SELECT id, name FROM policies WHERE id='withdom-1'")).mappings().one()
    assert row["id"] == "withdom-1"
    assert row["name"] == "WithDomains"
    engine.dispose()

    # 8. Re-upgrade: columns return with defaults; prior domain data is gone (expected).
    command.upgrade(cfg, HEAD_REV)
    engine = _engine(db)
    cols_re = _columns(engine)
    assert "blocked_domains_json" in cols_re and "allowed_domains_json" in cols_re
    with engine.connect() as conn:
        row2 = conn.execute(
            sa.text("SELECT blocked_domains_json, allowed_domains_json FROM policies WHERE id='withdom-1'")
        ).mappings().one()
    # Domain data present before downgrade was destroyed by downgrade; re-added column
    # backfills the '[]' default, not the old values.
    assert _json(row2["blocked_domains_json"]) == []
    assert _json(row2["allowed_domains_json"]) == []
    engine.dispose()
