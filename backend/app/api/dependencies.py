"""FastAPI dependency providers pulling services from app.state.container."""

from __future__ import annotations

from fastapi import Request

from backend.app.core.container import AppContainer
from backend.app.services.chat_service import ChatService
from backend.app.services.conflict_service import ConflictService
from backend.app.services.document_service import DocumentService


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


def get_document_service(request: Request) -> DocumentService:
    return request.app.state.container.document_service


def get_conflict_service(request: Request) -> ConflictService:
    return request.app.state.container.conflict_service


def get_chat_service(request: Request) -> ChatService:
    return request.app.state.container.chat_service
