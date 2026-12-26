from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.config import MAX_PROMPT_CHARS_CEILING

router = APIRouter(tags=["routing"])


class RouteRequest(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_PROMPT_CHARS_CEILING)


@router.post("/route")
async def route(payload: RouteRequest, request: Request) -> dict[str, object]:
    result = await request.app.state.router_service.route(payload.message)
    return result.model_dump(mode="json")

