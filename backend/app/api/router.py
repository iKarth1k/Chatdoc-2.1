"""Central API router registering all `/api/*` endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from backend.app.api import chat, conflicts, documents, health, retrieval

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(documents.router)
api_router.include_router(chat.router)
api_router.include_router(conflicts.router)
api_router.include_router(retrieval.router)
