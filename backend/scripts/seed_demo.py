"""Idempotent demo seed & local Ed25519 keypair provisioning script.

Usage:
    python -m backend.scripts.seed_demo
    python backend/scripts/seed_demo.py --no-write-env

Security note:
    - Generated Ed25519 private keys are ONLY stored in gitignored `backend/.env`
      (or printed as shell exports when `--print-private-key` is explicitly set).
    - NEVER commit `.env`, `.pem`, or `.db` files to Git.
"""

from __future__ import annotations

import argparse
import base64
import os
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from sqlalchemy import create_engine, event, func, inspect, select, text
from sqlalchemy.orm import Session

from backend.app.core.config import BACKEND_DIR, DATABASE_PATH, SQLITE_BUSY_TIMEOUT_MS
from backend.app.core.database import Base
import backend.app.models  # noqa: F401 - register all ORM models
from backend.app.models import AuditLog, Child, Parent, Policy
from backend.app.services.auth import hash_password, verify_password
from backend.app.services.policy_integrity import _canonicalize_policy

DEMO_PARENT_EMAIL = "parent@openguardkid.com"
DEMO_PARENT_PASSWORD = "OGK@PhuHuynh2026"
DEMO_PARENT_NAME = "Phụ huynh Demo (OpenGuard Kids)"
DEMO_PARENT_ID = "parent-demo-ogk"

DEMO_CHILD_NAME = "Bé Minh (Demo)"
DEMO_CHILD_AGE = 10
DEMO_CHILD_ID = "child-demo-be-minh"

DEMO_POLICY_NAME = "Chính sách Demo — Bé Minh"
DEMO_KEY_ID = "ed25519-demo-v1"
DEFAULT_ENV_PATH = BACKEND_DIR / ".env"


def generate_ed25519_keypair_b64() -> Tuple[str, str, str]:
    """Generate an Ed25519 keypair.

    Returns:
        Tuple of (private_key_b64, public_key_b64, public_key_pem_text).
    """
    private_key = ed25519.Ed25519PrivateKey.generate()
    public_key = private_key.public_key()

    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    return (
        base64.b64encode(private_pem).decode("ascii"),
        base64.b64encode(public_pem).decode("ascii"),
        public_pem.decode("ascii").strip(),
    )


def verify_ed25519_keypair_b64(private_b64: str, public_b64: str) -> Optional[str]:
    """Return decoded public PEM string if keypair is valid and matching, else None."""
    if not private_b64 or not public_b64:
        return None
    try:
        private_pem = base64.b64decode(private_b64)
        public_pem = base64.b64decode(public_b64)
        priv = serialization.load_pem_private_key(private_pem, password=None)
        pub = serialization.load_pem_public_key(public_pem)
        if not isinstance(priv, ed25519.Ed25519PrivateKey):
            return None
        if not isinstance(pub, ed25519.Ed25519PublicKey):
            return None
        derived_pub_pem = priv.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        if derived_pub_pem != public_pem:
            return None
        return public_pem.decode("ascii").strip()
    except Exception:
        return None


def parse_env_file(env_path: Path) -> Dict[str, str]:
    """Parse simple KEY=VALUE lines from an `.env` file."""
    values: Dict[str, str] = {}
    if not env_path.exists():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            values[key] = val
    return values


def upsert_env_file(env_path: Path, updates: Dict[str, str]) -> None:
    """Create or update KEY=VALUE entries in a gitignored `.env` file."""
    env_path.parent.mkdir(parents=True, exist_ok=True)
    existing_lines = (
        env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    )

    remaining = dict(updates)
    new_lines = []
    if not existing_lines:
        new_lines.append("# Local gitignored demo environment (DO NOT COMMIT)")

    for raw_line in existing_lines:
        stripped = raw_line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in remaining:
                new_lines.append(f"{key}={remaining.pop(key)}")
                continue
        new_lines.append(raw_line)

    for key, val in remaining.items():
        new_lines.append(f"{key}={val}")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def verify_aes_gcm_key_b64(key_b64: str) -> bool:
    """Return True if key_b64 is a valid URL-safe base64-encoded 16/24/32-byte AES-GCM key."""
    raw = (key_b64 or "").strip()
    if not raw:
        return False
    try:
        key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except Exception:
        return False
    return len(key) in (16, 24, 32)


def generate_aes_gcm_key_b64() -> str:
    """Generate a cryptographically secure 32-byte URL-safe base64 AES-GCM key."""
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")


def ensure_demo_aes_gcm_key(
    *,
    env_path: Path = DEFAULT_ENV_PATH,
    write_env: bool = True,
) -> Dict[str, Any]:
    """Ensure a valid OGK_AES_GCM_KEY exists in process env / gitignored `backend/.env`.

    Reuses an existing valid key from process env or `env_path` without overwriting.
    NEVER prints the secret key value to stdout.
    """
    file_env = parse_env_file(env_path)
    env_val = os.getenv("OGK_AES_GCM_KEY", "").strip()
    file_val = file_env.get("OGK_AES_GCM_KEY", "").strip()

    key_b64 = ""
    if verify_aes_gcm_key_b64(env_val):
        key_b64 = env_val
    elif verify_aes_gcm_key_b64(file_val):
        key_b64 = file_val

    generated_new = False
    if not key_b64:
        key_b64 = generate_aes_gcm_key_b64()
        generated_new = True

    os.environ["OGK_AES_GCM_KEY"] = key_b64

    persisted_to: Optional[Path] = None
    if write_env:
        if not verify_aes_gcm_key_b64(file_val):
            upsert_env_file(env_path, {"OGK_AES_GCM_KEY": key_b64})
        persisted_to = env_path

    return {
        "generated_new": generated_new,
        "env_file": str(persisted_to) if persisted_to else None,
    }


def ensure_demo_blind_index_key(
    *,
    env_path: Path = DEFAULT_ENV_PATH,
    write_env: bool = True,
) -> Dict[str, Any]:
    """Ensure a valid OGK_EVENT_SUBJECT_BLIND_INDEX_KEY (>=32 chars) exists in env / `backend/.env`.

    Reuses an existing valid key without overwriting. NEVER prints the secret value.
    """
    file_env = parse_env_file(env_path)
    env_val = os.getenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", "").strip()
    file_val = file_env.get("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", "").strip()

    key_val = ""
    if len(env_val) >= 32:
        key_val = env_val
    elif len(file_val) >= 32:
        key_val = file_val

    generated_new = False
    if not key_val:
        key_val = base64.urlsafe_b64encode(os.urandom(32)).decode("ascii").rstrip("=")
        generated_new = True

    os.environ["OGK_EVENT_SUBJECT_BLIND_INDEX_KEY"] = key_val

    persisted_to: Optional[Path] = None
    if write_env:
        if len(file_val) < 32:
            upsert_env_file(env_path, {"OGK_EVENT_SUBJECT_BLIND_INDEX_KEY": key_val})
        persisted_to = env_path

    return {
        "generated_new": generated_new,
        "env_file": str(persisted_to) if persisted_to else None,
    }


def ensure_demo_ed25519_keys(
    *,
    env_path: Path = DEFAULT_ENV_PATH,
    write_env: bool = True,
    rotate_keys: bool = False,
) -> Dict[str, Any]:
    """Ensure a valid Ed25519 keypair exists in process env / gitignored `backend/.env`."""
    file_env = parse_env_file(env_path)

    priv_b64 = os.getenv("POLICY_ED25519_PRIVATE_KEY_B64", "").strip() or file_env.get(
        "POLICY_ED25519_PRIVATE_KEY_B64", ""
    )
    pub_b64 = os.getenv("POLICY_ED25519_PUBLIC_KEY_B64", "").strip() or file_env.get(
        "POLICY_ED25519_PUBLIC_KEY_B64", ""
    )
    key_id = (
        os.getenv("POLICY_SIGNING_KEY_ID", "").strip()
        or file_env.get("POLICY_SIGNING_KEY_ID", "")
        or DEMO_KEY_ID
    )

    public_pem_text = None if rotate_keys else verify_ed25519_keypair_b64(priv_b64, pub_b64)
    generated_new = False

    if public_pem_text is None:
        priv_b64, pub_b64, public_pem_text = generate_ed25519_keypair_b64()
        generated_new = True

    os.environ["POLICY_ED25519_PRIVATE_KEY_B64"] = priv_b64
    os.environ["POLICY_ED25519_PUBLIC_KEY_B64"] = pub_b64
    os.environ["POLICY_SIGNING_KEY_ID"] = key_id

    persisted_to: Optional[Path] = None
    if write_env:
        updates = {
            "ENVIRONMENT": file_env.get("ENVIRONMENT", "development"),
            "ALLOWED_ORIGINS": file_env.get(
                "ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ),
            "POLICY_SIGNING_KEY_ID": key_id,
            "POLICY_ED25519_PRIVATE_KEY_B64": priv_b64,
            "POLICY_ED25519_PUBLIC_KEY_B64": pub_b64,
        }
        if "PAIRING_PEPPER" not in file_env:
            updates["PAIRING_PEPPER"] = f"demo-pepper-{secrets.token_hex(16)}"
        if "POLICY_SIGNING_SECRET" not in file_env:
            updates["POLICY_SIGNING_SECRET"] = f"demo-hmac-{secrets.token_hex(16)}"
        if not file_env.get("IP_HASH_SECRET", "").strip():
            updates["IP_HASH_SECRET"] = secrets.token_hex(24)
        upsert_env_file(env_path, updates)
        persisted_to = env_path

    return {
        "private_key_b64": priv_b64,
        "public_key_b64": pub_b64,
        "public_key_pem": public_pem_text,
        "key_id": key_id,
        "generated_new": generated_new,
        "env_file": str(persisted_to) if persisted_to else None,
    }


def build_demo_schedule_matrix() -> list[list[int]]:
    """Build a 7x48 schedule matrix blocking late-night sleep slots (02:00–05:30)."""
    matrix: list[list[int]] = []
    for _day in range(7):
        # 48 half-hour slots: slots 4..11 (02:00-05:59) blocked (0), rest allowed (1)
        row = [0 if 4 <= slot < 12 else 1 for slot in range(48)]
        matrix.append(row)
    return matrix


def build_demo_app_rules() -> list[dict[str, Any]]:
    """Default app rules matching Dashboard & Agent schema."""
    return [
        {
            "id": "demo-app-chrome",
            "name": "Google Chrome",
            "process_name": "chrome.exe",
            "sha256": "a" * 64,
            "group": "Học tập",
            "blocked": False,
        },
        {
            "id": "demo-app-steam",
            "name": "Steam Client",
            "process_name": "steam.exe",
            "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            "group": "Trò chơi",
            "blocked": True,
        },
    ]


def _make_engine(database_url: str):
    if database_url.startswith("sqlite:///"):
        raw_path = database_url[len("sqlite:///") :]
        if raw_path and raw_path != ":memory:":
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)

    connect_args = (
        {"check_same_thread": False, "timeout": SQLITE_BUSY_TIMEOUT_MS / 1000}
        if database_url.startswith("sqlite")
        else {}
    )
    eng = create_engine(database_url, connect_args=connect_args)

    if database_url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _record) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
            finally:
                cursor.close()

    return eng


def check_alembic_stamp_needed(database_url: Optional[str] = None) -> str:
    """Inspect DB and return an Alembic revision to stamp if tables exist without alembic_version.

    Returns:
        "" if normal `alembic upgrade head` can run directly, or the exact Alembic revision
        matching the existing schema columns (up to "head") when an existing `create_all`
        database lacks an `alembic_version` entry.
    """
    resolved_db_url = (
        (database_url or os.getenv("DATABASE_URL", "")).strip()
        or f"sqlite:///{DATABASE_PATH.as_posix()}"
    )
    eng = _make_engine(resolved_db_url)
    try:
        insp = inspect(eng)
        tables = set(insp.get_table_names())
        if "parents" not in tables:
            return ""
        has_ver = False
        if "alembic_version" in tables:
            with eng.connect() as conn:
                count = conn.execute(text("SELECT COUNT(*) FROM alembic_version")).scalar() or 0
                has_ver = count > 0
        if has_ver:
            return ""

        pol_cols = {c["name"] for c in insp.get_columns("policies")} if "policies" in tables else set()
        dev_cols = {c["name"] for c in insp.get_columns("devices")} if "devices" in tables else set()
        parent_cols = {c["name"] for c in insp.get_columns("parents")} if "parents" in tables else set()
        child_cols = {c["name"] for c in insp.get_columns("children")} if "children" in tables else set()
        audit_cols = {c["name"] for c in insp.get_columns("audit_logs")} if "audit_logs" in tables else set()
        event_cols = {c["name"] for c in insp.get_columns("events")} if "events" in tables else set()

        has_sessions = "sessions" in tables
        has_device_active = "is_active" in dev_cols
        has_event_idemp = "idempotency_key" in event_cols
        has_commands = "commands" in tables
        has_policy_domains = {"blocked_domains_json", "allowed_domains_json"}.issubset(pol_cols)
        has_device_refresh = {"access_token_expires_at", "refresh_token_hash"}.issubset(dev_cols)
        has_rbac_scope = "child_view_child_id" in parent_cols
        has_aes_gcm = (
            {"name_encrypted", "age_encrypted"}.issubset(child_cols)
            and {"old_value_encrypted", "new_value_encrypted"}.issubset(audit_cols)
        )
        has_login_rate_limits = "login_rate_limits" in tables
        has_event_enc = {"subject_encrypted", "subject_blind_index"}.issubset(event_cols)
        has_wipe_completed = "data_wipe_completed_at" in dev_cols
        has_wave2 = (
            {"app_groups", "app_group_items", "reward_tasks"}.issubset(tables)
            and {
                "totp_enabled",
                "totp_recovery_codes_hash_json",
                "totp_last_used_step",
            }.issubset(parent_cols)
        )

        if not has_sessions:
            return "cc9bccfd30da"
        if not has_device_active:
            return "a1b2c3d4e5f6"
        if not has_event_idemp:
            return "b4f1a2c3d4e5"
        if not has_commands:
            return "c6d7e8f9a0b1"
        if not has_policy_domains:
            return "e5f6a7b8c9d0"
        if not has_device_refresh:
            return "f7g8h9i0j1k2"
        if not has_rbac_scope:
            return "g1h2i3j4k5l6"
        if not has_aes_gcm:
            return "h2i3j4k5l6m7"
        if not has_login_rate_limits:
            return "i9k2l3m4n5o6_add_aes_gcm_encrypted_columns"
        if not has_event_enc:
            return "j0k1l2m3n4o5_add_login_rate_limits"
        if not has_wipe_completed:
            return "k2l3m4n5o6p7_relax_event_subject_nullable"
        if not has_wave2:
            return "l3m4n5o6p7q8"
        return "head"
    finally:
        eng.dispose()


def seed_demo_database(
    *,
    database_url: Optional[str] = None,
    private_key_b64: Optional[str] = None,
    public_key_b64: Optional[str] = None,
) -> Dict[str, Any]:
    """Idempotently ensure tables exist and seed Demo Parent, Demo Child, and Active Demo Policy."""
    resolved_db_url = (
        (database_url or os.getenv("DATABASE_URL", "")).strip()
        or f"sqlite:///{DATABASE_PATH.as_posix()}"
    )

    eng = _make_engine(resolved_db_url)
    try:
        Base.metadata.create_all(eng)

        with Session(eng) as db:
            now = datetime.now(timezone.utc)

            # 1. Demo Parent
            parent = db.execute(
                select(Parent).where(Parent.email == DEMO_PARENT_EMAIL)
            ).scalar_one_or_none()
            parent_created = False
            if parent is None:
                parent = Parent(
                    id=DEMO_PARENT_ID,
                    email=DEMO_PARENT_EMAIL,
                    password_hash=hash_password(DEMO_PARENT_PASSWORD),
                    full_name=DEMO_PARENT_NAME,
                    role="parent",
                    is_active=True,
                    consent_accepted_at=now,
                    failed_login_attempts=0,
                    locked_until=None,
                )
                db.add(parent)
                db.flush()
                db.add(
                    AuditLog(
                        parent_id=parent.id,
                        actor=f"Phụ huynh ({parent.full_name})",
                        action="register",
                        target_type="parent",
                        target_id=parent.id,
                        old_value="Seed Demo",
                        new_value="Khởi tạo tài khoản phụ huynh Demo",
                        ip_address="127.0.0.1",
                    )
                )
                parent_created = True
            else:
                parent.is_active = True
                parent.failed_login_attempts = 0
                parent.locked_until = None
                if parent.consent_accepted_at is None:
                    parent.consent_accepted_at = now
                if not verify_password(DEMO_PARENT_PASSWORD, parent.password_hash):
                    parent.password_hash = hash_password(DEMO_PARENT_PASSWORD)

            # 2. Demo Child
            child = db.execute(
                select(Child).where(
                    Child.parent_id == parent.id,
                    Child.name == DEMO_CHILD_NAME,
                )
            ).scalar_one_or_none()
            child_created = False
            if child is None:
                existing_id = db.get(Child, DEMO_CHILD_ID)
                child_id = (
                    DEMO_CHILD_ID
                    if existing_id is None
                    else f"child-demo-{secrets.token_hex(6)}"
                )
                child = Child(
                    id=child_id,
                    parent_id=parent.id,
                    name=DEMO_CHILD_NAME,
                    age=DEMO_CHILD_AGE,
                    bonus_today_min=0,
                )
                db.add(child)
                db.flush()
                child_created = True

            # 3. Active Demo Policy
            policy = db.execute(
                select(Policy).where(
                    Policy.child_id == child.id,
                    Policy.is_active == True,  # noqa: E712
                )
            ).scalar_one_or_none()
            policy_created = False
            if policy is None:
                max_ver = (
                    db.execute(
                        select(func.max(Policy.version)).where(Policy.child_id == child.id)
                    ).scalar()
                    or 0
                )
                next_ver = max_ver + 1
                policy_id = (
                    "policy-demo-be-minh-v1"
                    if next_ver == 1 and db.get(Policy, "policy-demo-be-minh-v1") is None
                    else f"policy-demo-{secrets.token_hex(8)}"
                )
                policy = Policy(
                    id=policy_id,
                    child_id=child.id,
                    name=DEMO_POLICY_NAME,
                    version=next_ver,
                    is_active=True,
                    weekday_limit_min=90,
                    weekend_limit_min=150,
                    group_limits_json={
                        "study_unlimited": True,
                        "study_min": 0,
                        "games_min": 45,
                        "entertainment_min": 45,
                    },
                    schedule_matrix_json=build_demo_schedule_matrix(),
                    app_rules_json=build_demo_app_rules(),
                    blocked_web_categories_json=[
                        "adult",
                        "gambling",
                        "social",
                        "cat-social",
                        "cat-games",
                        "cat-inappropriate",
                    ],
                    blocked_domains_json=[
                        "tiktok.com",
                        "roblox.com",
                        "w88.com",
                    ],
                    allowed_domains_json=[
                        "khanacademy.org",
                        "vio.edu.vn",
                    ],
                    safe_search_enabled=True,
                    created_by_parent_id=parent.id,
                )
                db.add(policy)
                db.flush()
                policy_created = True

            # Verify Ed25519 signature round-trip on the active policy when keys are provided
            signature_verified = False
            if private_key_b64 and public_key_b64:
                canonical = _canonicalize_policy(policy).encode("utf-8")
                priv = serialization.load_pem_private_key(
                    base64.b64decode(private_key_b64), password=None
                )
                pub = serialization.load_pem_public_key(base64.b64decode(public_key_b64))
                sig = priv.sign(canonical)
                pub.verify(sig, canonical)
                signature_verified = True

            db.commit()
            db.refresh(parent)
            db.refresh(child)
            db.refresh(policy)

            return {
                "database_url": resolved_db_url,
                "parent_id": parent.id,
                "parent_email": parent.email,
                "parent_created": parent_created,
                "child_id": child.id,
                "child_name": child.name,
                "child_created": child_created,
                "policy_id": policy.id,
                "policy_version": policy.version,
                "policy_created": policy_created,
                "ed25519_signature_verified": signature_verified,
            }
    finally:
        eng.dispose()


def main(argv: Optional[list[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description="Idempotent OpenGuard Kids demo keypair & database seeder."
    )
    parser.add_argument(
        "--env-file",
        default=str(DEFAULT_ENV_PATH),
        help="Path to gitignored .env file (default: backend/.env)",
    )
    parser.add_argument(
        "--no-write-env",
        action="store_true",
        help="Do not write generated keys to backend/.env (print exports only)",
    )
    parser.add_argument(
        "--rotate-keys",
        action="store_true",
        help="Force generation of a new Ed25519 keypair",
    )
    parser.add_argument(
        "--keys-only",
        action="store_true",
        help="Only ensure Ed25519 keys exist (skip DB seeding)",
    )
    parser.add_argument(
        "--check-alembic-stamp",
        action="store_true",
        help="Print Alembic revision to stamp if DB has unstamped create_all tables, then exit",
    )
    parser.add_argument(
        "--print-private-key",
        action="store_true",
        help="Also print POLICY_ED25519_PRIVATE_KEY_B64 export (use only locally)",
    )
    parser.add_argument(
        "--database-url",
        default=None,
        help="Override DATABASE_URL for seeding",
    )
    args = parser.parse_args(argv)

    if args.check_alembic_stamp:
        print(check_alembic_stamp_needed(args.database_url))
        return 0

    key_info = ensure_demo_ed25519_keys(
        env_path=Path(args.env_file),
        write_env=not args.no_write_env,
        rotate_keys=args.rotate_keys,
    )
    aes_info = ensure_demo_aes_gcm_key(
        env_path=Path(args.env_file),
        write_env=not args.no_write_env,
    )
    blind_idx_info = ensure_demo_blind_index_key(
        env_path=Path(args.env_file),
        write_env=not args.no_write_env,
    )

    print("=== OpenGuard Kids — Ed25519 Policy Signing Keys ===")
    print(f"Key status       : {'GENERATED NEW' if key_info['generated_new'] else 'REUSED EXISTING'}")
    print(f"AES-GCM key      : {'GENERATED NEW' if aes_info['generated_new'] else 'REUSED EXISTING'} (value redacted)")
    print(f"Blind index key  : {'GENERATED NEW' if blind_idx_info['generated_new'] else 'REUSED EXISTING'} (value redacted)")
    print(f"Signing Key ID   : {key_info['key_id']}")
    if key_info["env_file"]:
        print(f"Saved locally to : {key_info['env_file']} (gitignored — NEVER commit!)")
    else:
        print("Saved locally to : <not written (--no-write-env)>")
    if args.print_private_key:
        print(f"POLICY_ED25519_PRIVATE_KEY_B64={key_info['private_key_b64']}")
    print(f"POLICY_ED25519_PUBLIC_KEY_B64={key_info['public_key_b64']}")
    print("\n--- Ed25519 Public Key (PEM) ---")
    print(key_info["public_key_pem"])

    if args.keys_only:
        return 0

    seed_info = seed_demo_database(
        database_url=args.database_url,
        private_key_b64=key_info["private_key_b64"],
        public_key_b64=key_info["public_key_b64"],
    )

    print("\n=== OpenGuard Kids — Demo Seed Summary ===")
    print(f"Database URL     : {seed_info['database_url']}")
    print(
        f"Demo Parent      : {seed_info['parent_email']} / {DEMO_PARENT_PASSWORD} "
        f"({'created' if seed_info['parent_created'] else 'existing'})"
    )
    print(
        f"Demo Child       : {seed_info['child_name']} [id={seed_info['child_id']}] "
        f"({'created' if seed_info['child_created'] else 'existing'})"
    )
    print(
        f"Active Policy    : id={seed_info['policy_id']} v{seed_info['policy_version']} "
        f"({'created' if seed_info['policy_created'] else 'existing'})"
    )
    print(f"Ed25519 Verified : {seed_info['ed25519_signature_verified']}")

    print("\n--- Copy-Paste Env for Windows VM Agent (VirtualBox NAT 10.0.2.2) ---")
    print('$env:OGK_ENV = "production"')
    print('$env:OGK_BACKEND_URL = "http://10.0.2.2:8000"')
    print(f'$env:OGK_ED25519_PUBLIC_KEY_PEM = "{key_info["public_key_b64"]}"')
    print(f'$env:OGK_ED25519_KEY_ID = "{key_info["key_id"]}"')
    print(f'$env:OGK_CHILD_ID = "{seed_info["child_id"]}"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
