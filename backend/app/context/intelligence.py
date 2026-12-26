import asyncio
import re
import time
from collections.abc import Callable
from typing import TypeVar

from pydantic import ValidationError

from app.config import Settings
from app.context.extraction import infer_project_topic
from app.context.parsing import parse_json_object
from app.context.prompts import (
    CONTEXT_ANALYSIS_SYSTEM_PROMPT,
    MEMORY_UPDATE_SYSTEM_PROMPT,
    SUMMARY_UPDATE_SYSTEM_PROMPT,
    context_analysis_prompt,
    memory_update_prompt,
    summary_update_prompt,
)
from app.context.schemas import (
    SUMMARY_CHARS_CEILING,
    ContextAnalysis,
    MemoryChange,
    MemoryUpdate,
    SessionContextState,
    SummaryUpdate,
)
from app.models.gateway import ModelGateway
from app.models.registry import ModelRegistry
from app.routing.schema import deterministic_fallback

T = TypeVar("T")


class ContextIntelligence:
    """Router-model operations for context decisions and derived memory."""

    def __init__(self, gateway: ModelGateway, models: ModelRegistry, settings: Settings) -> None:
        self.gateway = gateway
        self.models = models
        self.settings = settings

    async def analyze(
        self,
        message: str,
        state: SessionContextState,
        recent_messages: list[dict[str, str]],
        *,
        reference_resolution_enabled: bool = True,
        smart_context_analysis_enabled: bool = True,
    ) -> tuple[ContextAnalysis, float, str, bool]:
        model = self.models.get_model("router").model
        if not smart_context_analysis_enabled:
            return (
                _fallback_analysis(
                    message,
                    state,
                    self.settings,
                    reference_resolution_enabled=reference_resolution_enabled,
                ),
                0.0,
                model,
                False,
            )
        prompt = context_analysis_prompt(message, state, recent_messages)
        started = time.perf_counter()
        analysis = await self._structured(
            CONTEXT_ANALYSIS_SYSTEM_PROMPT,
            prompt,
            ContextAnalysis.model_validate,
            timeout_seconds=self.settings.context_analysis_timeout_seconds,
        )
        if analysis is not None:
            return (
                _normalize_analysis(
                    analysis,
                    message,
                    state,
                    self.settings,
                    reference_resolution_enabled=reference_resolution_enabled,
                ),
                round((time.perf_counter() - started) * 1000, 2),
                model,
                False,
            )
        fallback = _fallback_analysis(
            message,
            state,
            self.settings,
            reference_resolution_enabled=reference_resolution_enabled,
        )
        return fallback, round((time.perf_counter() - started) * 1000, 2), model, True

    async def update_memory(
        self,
        state: SessionContextState,
        user_message: str,
        assistant_message: str,
        source_message_id: int,
    ) -> tuple[MemoryUpdate, float, str, bool]:
        model = self.models.get_model("router").model
        prompt = memory_update_prompt(state, user_message, assistant_message, source_message_id)
        started = time.perf_counter()
        update = await self._structured(
            MEMORY_UPDATE_SYSTEM_PROMPT,
            prompt,
            _parse_memory_update,
            timeout_seconds=self.settings.memory_update_timeout_seconds,
        )
        if update is not None:
            return update, round((time.perf_counter() - started) * 1000, 2), model, False
        return (
            MemoryUpdate(changes=[], memory_worthy=False),
            round((time.perf_counter() - started) * 1000, 2),
            model,
            True,
        )

    async def update_summary(
        self,
        state: SessionContextState,
        messages: list[str],
        through_message_id: int,
    ) -> tuple[SummaryUpdate, float, str, bool]:
        """A summary covering ``messages`` as well, or ``fallback=True`` when none was produced.

        A fallback carries the unchanged old summary: the caller must not treat the messages as
        summarized, otherwise their content would silently disappear from the context.
        """
        model = self.models.get_model("router").model
        prompt = summary_update_prompt(state, messages, through_message_id)
        started = time.perf_counter()
        update = await self._structured(
            SUMMARY_UPDATE_SYSTEM_PROMPT,
            prompt,
            _parse_summary_update,
            timeout_seconds=self.settings.summary_update_timeout_seconds,
        )
        if update is not None:
            return update, round((time.perf_counter() - started) * 1000, 2), model, False
        return (
            SummaryUpdate(summary=state.summary),
            round((time.perf_counter() - started) * 1000, 2),
            model,
            True,
        )

    async def _structured(
        self,
        system_prompt: str,
        prompt: str,
        validator: Callable[[object], T],
        *,
        timeout_seconds: float,
    ) -> T | None:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]
        deadline = asyncio.get_running_loop().time() + timeout_seconds
        for attempt in range(2):
            try:
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    return None
                result = await asyncio.wait_for(
                    self.gateway.generate(
                        model=self.models.get_model("router").model,
                        messages=messages,
                        structured=True,
                    ),
                    timeout=remaining,
                )
                # The gateway call is intentionally bounded here rather than at
                # specialist generation, whose timeout remains the larger Ollama
                # request budget.
                if asyncio.get_running_loop().time() > deadline:
                    return None
                return validator(parse_json_object(result.text))
            except asyncio.CancelledError:
                raise
            except Exception:
                if attempt == 0:
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Return only one valid JSON object matching the requested shape."
                            ),
                        }
                    )
        return None


_PLACEHOLDER_SUMMARY = re.compile(
    r"^\W*(?:<.*>|(?:the )?(?:full |updated |compact )*summary|none|n/?a|null|\.+|…)\W*$",
    re.IGNORECASE,
)


def _parse_summary_update(payload: object) -> SummaryUpdate:
    """Accept only a real summary; ``{}``, a blank or the echoed placeholder is a failed call."""
    if not isinstance(payload, dict):
        raise ValueError("Summary update must be an object")
    value = payload.get("summary")
    if value is None:
        texts = [item for item in payload.values() if isinstance(item, str) and item.strip()]
        value = texts[0] if len(texts) == 1 else None  # right content under another key
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        value = "\n".join(value)
    if not isinstance(value, str) or not value.strip() or _PLACEHOLDER_SUMMARY.match(value.strip()):
        raise ValueError("Summary update did not contain a summary")
    return SummaryUpdate(summary=value.strip()[:SUMMARY_CHARS_CEILING])


def _valid_changes(changes: object) -> list[MemoryChange]:
    """One malformed change must not discard the good ones next to it."""
    result: list[MemoryChange] = []
    for change in changes if isinstance(changes, list) else []:
        try:
            result.append(MemoryChange.model_validate(change))
        except ValidationError:
            continue
    return result[:32]


def _parse_memory_update(payload: object) -> MemoryUpdate:
    if not isinstance(payload, dict):
        raise ValueError("Memory update must be an object")
    if "changes" in payload:
        return MemoryUpdate.model_validate(
            {**payload, "changes": _valid_changes(payload["changes"])}
        )

    changes: list[object] = []
    for action, values in (("add", payload.get("add")), ("update", payload.get("update"))):
        if isinstance(values, dict):
            values = [
                {"category": category, "text": text, "action": action}
                for category, texts in values.items()
                for text in (texts if isinstance(texts, list) else [texts])
            ]
        if isinstance(values, list):
            changes.extend(
                value
                if isinstance(value, dict)
                else {"category": "facts", "text": str(value), "action": action}
                for value in values
            )
    for value in payload.get("remove", []):
        if isinstance(value, str):
            changes.append({"category": "facts", "text": value, "action": "remove", "id": value})
    return MemoryUpdate.model_validate({**payload, "changes": _valid_changes(changes)})


def _fallback_analysis(
    message: str,
    state: SessionContextState,
    settings: Settings,
    *,
    reference_resolution_enabled: bool = True,
) -> ContextAnalysis:
    reference_detected = reference_resolution_enabled and _has_context_reference(message)
    requires_history = reference_detected or bool(state.summary) or not state.memory.is_empty()
    return ContextAnalysis(
        expert=deterministic_fallback(message),
        confidence=0.35,
        topic=_infer_topic_from_request(message, state),
        requires_history=requires_history,
        requires_summary=requires_history and bool(state.summary),
        reference_detected=reference_detected,
        recent_turns_needed=settings.context_turns if requires_history else 0,
        memory_worthy=False,
    )


def _normalize_analysis(
    analysis: ContextAnalysis,
    message: str,
    state: SessionContextState,
    settings: Settings,
    *,
    reference_resolution_enabled: bool = True,
) -> ContextAnalysis:
    valid_memory_ids = {
        item.id
        for category in ("facts", "decisions", "constraints", "preferences", "open_tasks")
        for item in getattr(state.memory, category)
    }
    reference_detected = reference_resolution_enabled and (
        analysis.reference_detected or _has_context_reference(message)
    )
    requires_history = (
        analysis.requires_history
        or bool(analysis.relevant_memory_ids)
        or reference_detected
    )
    requires_summary = (analysis.requires_summary or reference_detected) and bool(state.summary)
    recent_turns_needed = min(
        settings.context_turns,
        analysis.recent_turns_needed
        if analysis.recent_turns_needed > 0
        else settings.context_turns if requires_history else 0,
    )
    topic = analysis.topic.strip() if analysis.topic else None
    topic = topic or _infer_topic_from_request(message, state)
    return analysis.model_copy(
        update={
            "topic": topic or None,
            "reference_detected": reference_detected,
            "requires_history": requires_history,
            "requires_summary": requires_summary,
            "relevant_memory_ids": [
                item_id for item_id in analysis.relevant_memory_ids if item_id in valid_memory_ids
            ],
            "recent_turns_needed": recent_turns_needed,
        }
    )


# Words that unambiguously point back at the earlier conversation.
_EXPLICIT_REFERENCE = re.compile(
    r"\b(?:previous|previously|earlier|same|continue|again|accordingly|discussed|decided|"
    r"go back|all three|historical|history|decisions|remaining|as above|the above|mentioned|"
    r"last time|so far|you said|we said|we decided|we agreed)\b|"
    r"\b(?:the|that|those|these)\s+(?:function|code|query|value|values|result|results|"
    r"formula|implementation|roots|calculation|expected value)\b|"
    r"\b(?:using the expected value|what did (?:we|i) tell you|what did we decide|"
    r"what were we about to|current requirement|current value)\b"
)
_PRONOUN = re.compile(r"\b(?:it|this|that|those|these|them)\b")
_ACTION_PRONOUN = re.compile(
    r"\b(?:explain|fix|modify|change|improve|rewrite|translate|convert|optimi[sz]e|refactor|"
    r"summari[sz]e|use|add|do|make|show|run|test|simplify|expand|shorten|extend|update|"
    r"implement|apply|keep|remove|redo|repeat)\s+(?:it|this|that|those|these|them)\b"
)
_SHORT_FOLLOWUP_WORDS = 9


def _has_context_reference(message: str) -> bool:
    """Does the message lean on earlier turns?

    Explicit back-references ("earlier", "we decided", "the function") always count. The bare
    pronouns it/this/that/those/them only count in a short, single-line follow-up ("now explain
    that", "do it again", "that should be faster"): in a long message or one carrying its own
    code they usually refer to something stated in the same message, and counting every such
    message as a reference needlessly pulls history, summary, and memory into the prompt.
    """
    lowered = message.lower()
    if _EXPLICIT_REFERENCE.search(lowered):
        return True
    if "```" in lowered or "\n" in message.strip():
        return False
    if not _PRONOUN.search(lowered):
        return False
    return len(lowered.split()) <= _SHORT_FOLLOWUP_WORDS or bool(_ACTION_PRONOUN.search(lowered))


def _infer_topic_from_request(message: str, state: SessionContextState) -> str | None:
    # A project the user just announced wins; otherwise keep the session's current topic.
    return infer_project_topic(message) or state.current_topic
