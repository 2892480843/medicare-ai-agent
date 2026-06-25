"""Auditor feedback on individual violations (F7 case feedback)."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.deps import get_command_service
from app.services.cqrs.commands import CommandService
from app.services.storage.store import get_store

router = APIRouter(prefix="/feedback", tags=["feedback"])

FeedbackVerdict = Literal["correct", "false_positive", "needs_review"]


class FeedbackRequest(BaseModel):
    case_id: str
    violation_index: int
    verdict: FeedbackVerdict
    comment: str | None = None


@router.post("")
async def add_feedback(
    req: FeedbackRequest,
    cmd: CommandService = Depends(get_command_service),
) -> dict:
    audit = await get_store().get_audit(req.case_id)
    if not audit:
        raise HTTPException(404, f"audit not found: {req.case_id}")
    violations = audit.get("violations", [])
    if req.violation_index < 0 or req.violation_index >= len(violations):
        raise HTTPException(400, "violation_index out of range")
    # CommandService: 落库 → 发布 FeedbackSubmitted 事件 (驱动 F7 学习闭环)
    return await cmd.submit_feedback(
        req.case_id, req.violation_index, req.verdict, req.comment,
    )


@router.get("")
async def list_feedback(limit: int = 100):
    return await get_store().list_feedback(limit=limit)
