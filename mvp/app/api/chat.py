"""Conversational copilot API — streaming + non-streaming Q&A."""
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.services.agent.copilot import build_data_context, copilot_answer, stream_copilot_answer

router = APIRouter(prefix="/chat", tags=["chat"])


class ChatRequest(BaseModel):
    question: str


@router.post("/ask")
async def ask(req: ChatRequest) -> dict:
    """Non-streaming Q&A (returns full answer)."""
    answer = await copilot_answer(req.question)
    return {"question": req.question, "answer": answer}


@router.post("/stream")
async def stream(req: ChatRequest):
    """Streaming Q&A (SSE: each chunk is a text delta)."""
    async def gen():
        async for chunk in stream_copilot_answer(req.question):
            # SSE data line; escape newlines
            for line in chunk.split("\n"):
                yield f"data: {line}\n"
            if "\n" in chunk:
                yield "data: \n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.get("/context")
async def context_preview() -> dict:
    """Preview the data context fed to the LLM (debug/transparency)."""
    return {"context": await build_data_context()}
