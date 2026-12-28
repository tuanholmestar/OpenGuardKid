"""FastAPI application entry point."""

from contextlib import asynccontextmanager
import os
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.app.api.health import router as health_router
from backend.app.api.auth import router as auth_router
from backend.app.api.admin import router as admin_router
from backend.app.api.children import router as children_router
from backend.app.api.app_groups import router as app_groups_router
from backend.app.api.reward_tasks import router as reward_tasks_router
from backend.app.api.devices import router as devices_router
from backend.app.api.pairing import router as pairing_router
from backend.app.api.heartbeat import router as heartbeat_router
from backend.app.api.policies import router as policies_router
from backend.app.api.audit_log import router as audit_log_router
from backend.app.api.agent import router as agent_router
from backend.app.api.events import router as events_router
from backend.app.api.commands import router as commands_router
from backend.app.api.reports import router as reports_router
from backend.app.api.access_requests import router as access_requests_router
from backend.app.api.ws_agent import router as ws_agent_router
from backend.app.core.config import ALLOWED_ORIGINS, BACKEND_DIR
from backend.app.services.retention import retention_scheduler, should_autostart_retention

DEFAULT_DASHBOARD_DIST_DIR = BACKEND_DIR.parent / "dashboard" / "dist"

RESERVED_SPA_PREFIXES: frozenset[str] = frozenset(
    {
        "admin",
        "auth",
        "children",
        "devices",
        "pairing",
        "heartbeat",
        "policies",
        "audit-logs",
        "api",
        "events",
        "commands",
        "reports",
        "access-requests",
        "ws",
        "health",
        "docs",
        "openapi.json",
        "redoc",
    }
)
RESERVED_API_PREFIXES = RESERVED_SPA_PREFIXES


def should_serve_dashboard(dist_dir: Optional[Path] = None) -> bool:
    """Return True when single-origin Dashboard SPA serving should be enabled.

    Controlled by ``OGK_SERVE_DASHBOARD`` (default ``"auto"``):
    - ``"auto"``: enabled when ``dashboard/dist/index.html`` exists and
      ``PYTEST_CURRENT_TEST`` is not set.
    - ``"true"``: force enable when ``dist/index.html`` exists.
    - ``"false"``: disable.
    """
    target_dir = dist_dir if dist_dir is not None else DEFAULT_DASHBOARD_DIST_DIR
    has_index = (target_dir / "index.html").is_file()
    mode = os.getenv("OGK_SERVE_DASHBOARD", "auto").strip().lower()
    if mode in ("false", "0", "no", "off"):
        return False
    if mode in ("true", "1", "yes", "on"):
        return has_index
    return has_index and not bool(os.getenv("PYTEST_CURRENT_TEST"))


def configure_dashboard_spa(
    app: FastAPI,
    dist_dir: Optional[Path] = None,
) -> bool:
    """Configure static asset serving and GET-only SPA fallback for a built Vite dashboard.

    Returns True if ``dist_dir / "index.html"`` exists and routes were configured,
    False otherwise.
    """
    resolved_dist = (dist_dir if dist_dir is not None else DEFAULT_DASHBOARD_DIST_DIR).resolve()
    index_file = resolved_dist / "index.html"
    if not index_file.is_file():
        return False

    if any(getattr(route, "name", None) == "dashboard_spa_root" for route in app.routes):
        return True

    assets_dir = resolved_dist / "assets"
    if assets_dir.is_dir():
        app.mount(
            "/assets",
            StaticFiles(directory=str(assets_dir)),
            name="dashboard-assets",
        )

    @app.get("/", include_in_schema=False, name="dashboard_spa_root")
    def dashboard_spa_root() -> FileResponse:
        return FileResponse(index_file)

    @app.get("/{full_path:path}", include_in_schema=False, name="dashboard_spa_fallback")
    def dashboard_spa_fallback(full_path: str) -> FileResponse:
        if "\x00" in full_path or "\\" in full_path:
            raise HTTPException(status_code=404, detail="Not Found")

        rel_path = full_path.lstrip("/")
        if not rel_path:
            return FileResponse(index_file)

        first_segment = rel_path.split("/", 1)[0]
        if first_segment in RESERVED_SPA_PREFIXES or ":" in first_segment:
            raise HTTPException(status_code=404, detail="Not Found")

        try:
            resolved = (resolved_dist / rel_path).resolve()
        except (OSError, ValueError):
            raise HTTPException(status_code=404, detail="Not Found")

        if not resolved.is_relative_to(resolved_dist):
            raise HTTPException(status_code=404, detail="Not Found")

        if resolved.is_file():
            return FileResponse(resolved)

        return FileResponse(index_file)

    return True


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Manage background services across application startup and shutdown."""
    if should_autostart_retention():
        retention_scheduler.start()
    try:
        yield
    finally:
        await retention_scheduler.stop()


app = FastAPI(title="OpenGuard Kids Backend", lifespan=lifespan)

# CORS configuration for Dashboard - use config for credentials support
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["*"],
)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(children_router)
app.include_router(app_groups_router)
app.include_router(reward_tasks_router)
app.include_router(devices_router)
app.include_router(pairing_router)
app.include_router(heartbeat_router)
app.include_router(policies_router)
app.include_router(audit_log_router)
app.include_router(agent_router)
app.include_router(events_router)
app.include_router(commands_router)
app.include_router(reports_router)
app.include_router(access_requests_router)
app.include_router(ws_agent_router)

if should_serve_dashboard(DEFAULT_DASHBOARD_DIST_DIR):
    configure_dashboard_spa(app, DEFAULT_DASHBOARD_DIST_DIR)

