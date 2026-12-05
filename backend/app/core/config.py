"""Stable paths and settings for the backend database."""

from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BACKEND_DIR / "data"
DATABASE_PATH = DATA_DIR / "openguard_kids.db"
DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"

# SQLite waits up to five seconds when another connection holds a write lock.
SQLITE_BUSY_TIMEOUT_MS = 5_000
