"""FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.health import router as health_router
from backend.app.api.auth import router as auth_router
from backend.app.api.children import router as children_router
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
from backend.app.core.config import ALLOWED_ORIGINS

app = FastAPI(title="OpenGuard Kids Backend")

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
app.include_router(children_router)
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
