import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.streaming import with_heartbeat
from app.config import MAX_PROMPT_CHARS_CEILING

router = APIRouter(tags=["chat"])


class ChatRequest(BaseModel):
    # Settings.max_prompt_chars (operator-configurable) is enforced by the orchestrator and
    # reported as INPUT_TOO_LONG; this ceiling only bounds the payload size.
    message: str = Field(min_length=1, max_length=MAX_PROMPT_CHARS_CEILING)
    mode: str = Field(default="auto", pattern="^(auto|conversation|stem|coding)$")
    session_id: str | None = None
    # Answer the conversation's newest prompt again, replacing its previous answer.
    regenerate: bool = False


@router.post("/chat")
async def chat(payload: ChatRequest, request: Request) -> dict[str, object]:
    return await request.app.state.orchestrator.chat(
        message=payload.message,
        mode=payload.mode,
        session_id=payload.session_id,
        regenerate=payload.regenerate,
    )


@router.post("/chat/stream")
async def chat_stream(payload: ChatRequest, request: Request) -> StreamingResponse:
    async def events() -> AsyncIterator[str]:
        source = request.app.state.orchestrator.stream_chat(
            message=payload.message,
            mode=payload.mode,
            session_id=payload.session_id,
            regenerate=payload.regenerate,
        )
        heartbeat = request.app.state.settings.stream_heartbeat_seconds
        async for event in with_heartbeat(source, heartbeat):
            yield json.dumps(event, separators=(",", ":")) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson")

