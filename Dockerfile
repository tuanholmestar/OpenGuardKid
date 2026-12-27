# Multi-stage Dockerfile for OpenGuard Kids (1-2 family self-hosted HTTPS deployment)
# Serves BOTH the built Parent Dashboard SPA and the FastAPI Backend + WebSocket
# from a single origin on port 8000, using a persistent SQLite volume at /data.

# Stage 1: Build React + Vite Parent Dashboard
FROM node:20-alpine AS dashboard-builder
WORKDIR /build/dashboard
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci
COPY dashboard/ ./
ENV VITE_USE_MOCK=false
RUN npm run build

# Stage 2: Python FastAPI Backend + Built Dashboard SPA
FROM python:3.11-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OGK_SERVE_DASHBOARD=true \
    DATABASE_URL=sqlite:////data/openguard_kids.db

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/
COPY --from=dashboard-builder /build/dashboard/dist ./dashboard/dist

RUN mkdir -p /data

EXPOSE 8000

# Run Alembic migrations cleanly on startup, then launch uvicorn on 0.0.0.0:8000
CMD ["sh", "-c", "cd /app/backend && alembic -c alembic.ini upgrade head && cd /app && exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
