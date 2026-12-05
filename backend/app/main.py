"""FastAPI application entry point."""

from fastapi import FastAPI

from backend.app.api.health import router as health_router

app = FastAPI(title="OpenGuard Kids Backend")
app.include_router(health_router)
