"""Shared FastAPI dependencies — wire CQRS services from app state.

Keeps the service layer framework-agnostic: the `Request` coupling lives here,
not inside CommandService/QueryService.
"""
from __future__ import annotations

from fastapi import Request

from app.services.cqrs.commands import CommandService
from app.services.cqrs.queries import QueryService
from app.services.knows.client import KnowsClient


def get_knows(request: Request) -> KnowsClient:
    return request.app.state.knows


def get_command_service(request: Request) -> CommandService:
    return CommandService(
        knows=getattr(request.app.state, "knows", None),
        bus=getattr(request.app.state, "event_bus", None),
    )


def get_query_service(request: Request) -> QueryService:
    return QueryService(feed=getattr(request.app.state, "feed", None))
