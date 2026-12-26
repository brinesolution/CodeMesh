import asyncio
import re
import time

from app.config import Settings
from app.context.tokens import fit_tokens
from app.core.errors import RouterFailure
from app.models.gateway import ModelGateway
from app.models.registry import ModelRegistry, ModelSpec
from app.routing.prompt import ROUTE_SCHEMA, ROUTER_SYSTEM_PROMPT
from app.routing.rules import rule_route, strong_evidence, weak_evidence
from app.routing.schema import ExpertRoute, RouteDecision, RouteResult, parse_route_output


class RouterService:
    def __init__(
        self,
        gateway: ModelGateway,
        router: ModelSpec | ModelRegistry,
        settings: Settings,
    ) -> None:
        self.gateway = gateway
        self._models = router if isinstance(router, ModelRegistry) else None
        self._router_spec = router if isinstance(router, ModelSpec) else None
        self.settings = settings

    def _current_router(self) -> ModelSpec:
        if self._models is not None:
            return self._models.get_model("router")
        assert self._router_spec is not None
        return self._router_spec

    async def warm_up(self) -> None:
        """Load the router now. Its first load can outlast the time a message may wait for it."""
        await self.gateway.generate(
            model=self._current_router().model,
            messages=[
                {"role": "system", "content": ROUTER_SYSTEM_PROMPT},
                {"role": "user", "content": "Hello"},
            ],
            structured=ROUTE_SCHEMA,
        )

    async def route(
        self,
        message: str,
        recent: list[dict[str, str]] | None = None,
        previous_expert: ExpertRoute | None = None,
    ) -> RouteResult:
        """Classify ``message``.

        ``recent`` (trimmed prior turns) lets the router resolve follow-ups such as "now explain
        that"; ``previous_expert`` lets an unsure router keep a clear follow-up on the same
        specialist instead of flipping on a short, context-free sentence. Both count only for a
        follow-up. Shown to every message, a chat about code pulled new subjects ("What is 12
        times 7?") to the coding expert: 61 of 75 right, against 69 when only follow-ups see it.
        """
        started = time.perf_counter()
        if not _is_followup(message):
            recent = previous_expert = None
        router_model = self._current_router().model
        messages = [
            {"role": "system", "content": ROUTER_SYSTEM_PROMPT},
            {"role": "user", "content": _router_user_prompt(message, recent)},
        ]
        decision: RouteDecision | None = None
        deadline = asyncio.get_running_loop().time() + self.settings.route_timeout_seconds
        for attempt in range(2):
            try:
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    raise TimeoutError("router deadline exceeded")
                result = await asyncio.wait_for(
                    self.gateway.generate(
                        model=router_model, messages=messages, structured=ROUTE_SCHEMA
                    ),
                    timeout=remaining,
                )
                decision = parse_route_output(result.text)
                if result.choice_probability is not None:
                    decision = decision.model_copy(
                        update={"confidence": round(result.choice_probability, 2)}
                    )
                break
            except Exception as exc:
                if attempt == 1:
                    fallback = rule_route(message)[0]
                    if previous_expert is not None:
                        fallback = previous_expert
                    elapsed = (time.perf_counter() - started) * 1000
                    return RouteResult(
                        mode="auto",
                        expert=fallback,
                        confidence=0.35,
                        reason="Deterministic fallback used after router output failure.",
                        router_model=router_model,
                        latency_ms=round(elapsed, 2),
                        routing_fallback=True,
                        low_confidence=True,
                    )
                messages.append(
                    {
                        "role": "user",
                        "content": "Return only valid JSON with expert, confidence, and reason.",
                    }
                )
                _ = exc
        if decision is None:
            raise RouterFailure("Router did not produce a route decision.")
        elapsed = (time.perf_counter() - started) * 1000
        unsure = decision.confidence < self.settings.router_confidence_threshold
        evidence = strong_evidence(message)
        adjusted = False
        if evidence is not None:
            # Context, not a lone word, so it may overrule even a confident router.
            if evidence[0] is not decision.expert:
                decision = _adjust(
                    decision, evidence[0], "The request itself clearly asks for this specialist."
                )
                adjusted = True
        elif unsure:
            if previous_expert is not None:
                hint, reason = previous_expert, "Unsure follow-up kept on the previous specialist."
            else:
                words = weak_evidence(message)
                hint = words[0] if words else ExpertRoute.CONVERSATION
                reason = "Unsure router settled by the subject of the request."
            if hint is not decision.expert:
                confidence = decision.confidence if previous_expert is not None else 0.65
                decision = _adjust(decision, hint, reason, confidence)
                adjusted = True
        return RouteResult(
            **decision.model_dump(),
            mode="auto",
            router_model=router_model,
            latency_ms=round(elapsed, 2),
            routing_fallback=adjusted,
            low_confidence=decision.confidence < self.settings.router_confidence_threshold,
        )

    def manual(self, mode: str) -> RouteResult:
        mapping = {
            "conversation": ExpertRoute.CONVERSATION,
            "stem": ExpertRoute.STEM,
            "coding": ExpertRoute.CODING,
        }
        if mode not in mapping:
            raise ValueError(f"Unsupported manual mode: {mode}")
        return RouteResult(
            mode=mode,
            expert=mapping[mode],
            confidence=1.0,
            reason="Manual expert selected by the user.",
            router_model=None,
            latency_ms=0.0,
        )


def _adjust(
    decision: RouteDecision, expert: ExpertRoute, reason: str, confidence: float = 0.65
) -> RouteDecision:
    return decision.model_copy(
        update={"expert": expert, "confidence": confidence, "reason": reason}
    )


_FOLLOWUP_WORDS = re.compile(
    r"\b(?:it|that|this|those|these|them|same|again|previous|earlier|above|continue|now|also|"
    r"instead|rather|too)\b",
    re.IGNORECASE,
)


def _is_followup(message: str) -> bool:
    """A short message that leans on earlier turns ("now explain that", "do it in Java")."""
    return len(message.split()) <= 14 and bool(_FOLLOWUP_WORDS.search(message))


ROUTED_TOKENS = 1500  # the start and the end of a long message are enough to classify it


def _router_user_prompt(message: str, recent: list[dict[str, str]] | None) -> str:
    message = fit_tokens(message, ROUTED_TOKENS)
    if not recent:
        return message
    lines = [f"{item['role']}: {item['content'][:240]}" for item in recent[-4:]]
    return (
        "RECENT CONVERSATION (only to resolve follow-ups):\n"
        + "\n".join(lines)
        + f"\n\nCURRENT REQUEST TO CLASSIFY:\n{message}"
    )
