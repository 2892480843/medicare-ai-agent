"""Shared FastAPI dependencies — wire CQRS services from app state.

Keeps the service layer framework-agnostic: the `Request` coupling lives here,
not inside CommandService/QueryService.
"""
from __future__ import annotations

from fastapi import Depends, Request

from app.core.auth import User, get_current_user
from app.services.cqrs.commands import CommandService
from app.services.cqrs.queries import QueryService
from app.services.knows.client import KnowsClient


def get_knows(request: Request) -> KnowsClient:
    return request.app.state.knows


def get_command_service(
    request: Request, user: User = Depends(get_current_user)
) -> CommandService:
    # depending on get_current_user gates the route behind auth (when enabled)
    # and supplies the actor stamped onto emitted events (identity audit trail)
    return CommandService(
        knows=getattr(request.app.state, "knows", None),
        bus=getattr(request.app.state, "event_bus", None),
        actor=user.username,
    )


def get_query_service(
    request: Request, user: User = Depends(get_current_user)
) -> QueryService:
    return QueryService(feed=getattr(request.app.state, "feed", None))
