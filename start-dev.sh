#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="./.venv/bin/python"
UVICORN_BIN="./.venv/bin/uvicorn"
ALEMBIC_BIN="../.venv/bin/alembic"

if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "[Error] Không tìm thấy virtualenv tại ./.venv"
  exit 1
fi

# 1. Ensure backend/.env exists with a persistent OGK_AES_GCM_KEY (never overwrite)
if [[ ! -f "backend/.env" ]]; then
  KEY="$("$PYTHON_BIN" -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode("ascii"))')"
  {
    echo "# Auto-generated local development config (gitignored)"
    echo "ENVIRONMENT=development"
    echo "ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173"
    echo "OGK_AES_GCM_KEY=${KEY}"
  } > backend/.env
  echo "[Setup] Đã tạo backend/.env với OGK_AES_GCM_KEY cố định."
fi

# 2. Load backend/.env into current shell
set -a
# shellcheck disable=SC1091
source backend/.env
set +a

# 3. Apply Alembic migrations automatically
echo "[DB] Đang chạy migration..."
(cd backend && "$ALEMBIC_BIN" upgrade head)

# 4. Warn early (do NOT delete data) if existing encrypted rows fail to decrypt
"$PYTHON_BIN" - <<'PY' || true
import sqlite3
from pathlib import Path
from backend.app.core.crypto import decrypt_sensitive

db = Path("backend/data/openguard_kids.db")
if db.exists():
    con = sqlite3.connect(db)
    try:
        rows = con.execute(
            "SELECT id, name_encrypted FROM children WHERE name_encrypted IS NOT NULL LIMIT 5"
        ).fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        con.close()
    for cid, enc in rows:
        try:
            decrypt_sensitive(enc)
        except Exception as exc:
            print(f"[WARNING] Child {cid} không giải mã được bằng OGK_AES_GCM_KEY hiện tại ({exc.__class__.__name__}).")
            print("[WARNING] Hãy dán lại key cũ vào backend/.env, hoặc reset DB dev sạch:")
            print("          rm -f backend/data/openguard_kids.db* && (cd backend && ../.venv/bin/alembic upgrade head)")
            break
PY

# 5. Start backend and frontend in parallel; stop both on Ctrl+C
cleanup() {
  echo ""
  echo "[Stop] Đang tắt Backend và Frontend..."
  kill "${UV_PID:-}" "${VITE_PID:-}" 2>/dev/null || true
}
trap cleanup INT TERM EXIT

echo "[Backend]  http://0.0.0.0:8000"
"$UVICORN_BIN" backend.app.main:app --host 0.0.0.0 --port 8000 --reload &
UV_PID=$!

echo "[Frontend] http://localhost:5173"
(cd dashboard && npm run dev -- --port 5173) &
VITE_PID=$!

wait -n "$UV_PID" "$VITE_PID"

