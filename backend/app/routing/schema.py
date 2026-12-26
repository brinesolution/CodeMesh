import json
import re
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class ExpertRoute(StrEnum):
    CONVERSATION = "conversation"
    STEM = "stem"
    CODING = "coding"


class RouteDecision(BaseModel):
    expert: ExpertRoute
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(default="Router did not give a reason.", min_length=1, max_length=160)

    @field_validator("reason", mode="before")
    @classmethod
    def _shorten_reason(cls, value: object) -> object:
        # Small routers often write long explanations. A long (or missing) reason is cosmetic and
        # must never discard an otherwise valid routing decision.
        text = " ".join(str(value).split()) if value is not None else ""
        if not text:
            return "Router did not give a reason."
        return text if len(text) <= 160 else text[:157].rstrip() + "..."

    @field_validator("confidence", mode="before")
    @classmethod
    def _normalize_confidence(cls, value: object) -> object:
        try:
            number = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return value
        if 1.0 < number <= 100.0:  # "95" meaning 95%
            number /= 100.0
        return min(1.0, max(0.0, number))


class RouteResult(RouteDecision):
    mode: str = "auto"
    router_model: str | None = None
    latency_ms: float | None = None
    routing_fallback: bool = False
    low_confidence: bool = False
    topic: str | None = None
    context_router_model: str | None = None
    context_latency_ms: float | None = None
    context_fallback: bool = False
    requires_history: bool = False
    requires_summary: bool = False
    reference_detected: bool = False
    recent_turns_needed: int = 0


def _clean_router_text(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.IGNORECASE | re.DOTALL).strip()


def parse_route_output(text: str) -> RouteDecision:
    cleaned = _clean_router_text(text)
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL | re.IGNORECASE)
    candidates = [fenced.group(1)] if fenced else []
    candidates.append(cleaned)
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        candidates.append(match.group(0))
    for candidate in candidates:
        try:
            payload = json.loads(candidate)
            return RouteDecision.model_validate(payload)
        except (json.JSONDecodeError, ValueError, TypeError):
            continue
    raise ValueError("Router output did not contain a valid route decision.")
