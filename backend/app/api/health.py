"""Health check endpoint."""

from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
def health_check() -> dict[str, str]:
    """Return the basic health status of the backend service."""
    return {"status": "ok", "service": "OpenGuard Kids Backend"}
