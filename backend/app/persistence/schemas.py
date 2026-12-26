from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.timestamps import UtcDatetime


class MessageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    created_at: UtcDatetime
    route: str | None = None
    model: str | None = None
    route_confidence: float | None = None
    route_latency_ms: float | None = None
    generation_latency_ms: float | None = None
    validation_status: str | None = None


class SessionCreate(BaseModel):
    preferred_mode: Literal["auto", "conversation", "stem", "coding"] = "auto"
    title: str = Field(default="New chat", max_length=200)


class SessionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    created_at: UtcDatetime
    updated_at: UtcDatetime
    preferred_mode: str


class SessionDetail(SessionSummary):
    messages: list[MessageView]
    has_more: bool
    next_before_created_at: UtcDatetime | None
    next_before_id: int | None
