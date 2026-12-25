"""Aggregates every v1 router."""

from fastapi import APIRouter

from app.api.v1 import (
    auth,
    chat,
    documents,
    health,
    insights,
    notes,
    study,
    voice,
    workspaces,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(workspaces.router)
api_router.include_router(workspaces.invitations_router)
api_router.include_router(documents.router)
api_router.include_router(chat.router)
api_router.include_router(notes.router)
api_router.include_router(insights.router)
api_router.include_router(study.router)
api_router.include_router(voice.router)
