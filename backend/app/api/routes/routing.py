from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.config import MAX_PROMPT_CHARS_CEILING
from app.routing.schema import ExpertRoute

router = APIRouter(tags=["routing"])


class RecentMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=MAX_PROMPT_CHARS_CEILING)


class RouteRequest(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_PROMPT_CHARS_CEILING)
    # The chat before the message, so follow-ups can be tried without creating a chat.
    recent: list[RecentMessage] = Field(default_factory=list, max_length=12)
    previous_expert: ExpertRoute | None = None


@router.post("/route")
async def route(payload: RouteRequest, request: Request) -> dict[str, object]:
    result = await request.app.state.router_service.route(
        payload.message,
        recent=[item.model_dump() for item in payload.recent] or None,
        previous_expert=payload.previous_expert,
    )
    return result.model_dump(mode="json")

