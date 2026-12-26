import asyncio
import re
import time
from collections.abc import Callable
from typing import TypeVar

from app.config import Settings
from app.context.extraction import infer_project_topic
from app.context.notes import candidate_sentences
from app.context.parsing import parse_json_object
from app.context.prompts import (
    MEMORY_KIND_SCHEMA,
    MEMORY_KIND_SYSTEM_PROMPT,
    SUMMARY_UPDATE_SYSTEM_PROMPT,
    TOPIC_SCHEMA,
    TOPIC_SYSTEM_PROMPT,
    summary_update_prompt,
)
from app.context.schemas import (
    SUMMARY_CHARS_CEILING,
    ContextAnalysis,
    MemoryCategory,
    MemoryChange,
    MemoryUpdate,
    SessionContextState,
    SummaryUpdate,
)
from app.context.text import truncate_middle
from app.models.gateway import ModelGateway
from app.models.registry import ModelRegistry

T = TypeVar("T")
TOPIC_SOURCE_CHARS = 1200
_CATEGORY_OF_KIND: dict[str, MemoryCategory] = {
    "fact": "facts",
    "decision": "decisions",
    "rule": "constraints",
    "preference": "preferences",
    "task": "open_tasks",
}


class ContextIntelligence:
    """Router-model operations for context decisions and derived memory."""

    def __init__(self, gateway: ModelGateway, models: ModelRegistry, settings: Settings) -> None:
        self.gateway = gateway
        self.models = models
        self.settings = settings

    def analyze(
        self,
        message: str,
        state: SessionContextState,
        *,
        reference_resolution_enabled: bool = True,
    ) -> ContextAnalysis:
        """What the request needs from earlier turns, decided from its own words.

        This used to be a router-model call before every answer. It added up to ten seconds, and
        the default model answered with the empty example from the prompt.
        """
        reference_detected = reference_resolution_enabled and _has_context_reference(message)
        requires_history = (
            reference_detected or bool(state.summary) or not state.memory.is_empty()
        )
        return ContextAnalysis(
            # A project the user just announced wins; otherwise the session's topic stays until
            # the background topic call has looked at this message.
            topic=infer_project_topic(message) or state.current_topic,
            requires_history=requires_history,
            requires_summary=requires_history and bool(state.summary),
            reference_detected=reference_detected,
            recent_turns_needed=self.settings.context_turns if requires_history else 0,
        )

    async def detect_topic(self, message: str) -> str | None:
        """A short label for a message that opens or changes the subject, else ``None``."""
        if len(message.split()) < 3 or _has_context_reference(message):
            return None  # "now explain that" continues the current topic
        project = infer_project_topic(message)
        if project:
            return project
        return await self._structured(
            TOPIC_SYSTEM_PROMPT,
            truncate_middle(message, TOPIC_SOURCE_CHARS),
            _parse_topic,
            timeout_seconds=self.settings.context_analysis_timeout_seconds,
            structured=TOPIC_SCHEMA,
        )

    async def update_memory(self, user_message: str) -> tuple[MemoryUpdate, float, str, bool]:
        """Sort the user's own statements into memory; ``fallback=True`` when no call worked.

        The model never writes the note itself. A message with only questions, requests or code
        costs no model call.
        """
        model = self.models.get_model("router").model
        started = time.perf_counter()
        deadline = started + self.settings.memory_update_timeout_seconds
        changes: list[MemoryChange] = []
        asked = answered = 0
        for sentence in candidate_sentences(user_message):
            remaining = deadline - time.perf_counter()
            asked += 1
            kind = (
                await self._structured(
                    MEMORY_KIND_SYSTEM_PROMPT,
                    sentence,
                    _parse_memory_kind,
                    timeout_seconds=remaining,
                    structured=MEMORY_KIND_SCHEMA,
                )
                if remaining > 0
                else None
            )
            if kind is None:
                continue
            answered += 1
            category = _CATEGORY_OF_KIND.get(kind)
            if category is not None:
                changes.append(MemoryChange(category=category, text=sentence))
        return (
            MemoryUpdate(changes=changes, memory_worthy=bool(changes)),
            round((time.perf_counter() - started) * 1000, 2),
            model,
            asked > 0 and answered == 0,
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
        structured: bool | dict[str, object] = True,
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
                        structured=structured,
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


def _parse_memory_kind(payload: object) -> str:
    kind = payload.get("kind") if isinstance(payload, dict) else None
    if kind != "none" and kind not in _CATEGORY_OF_KIND:
        raise ValueError("Unknown memory kind")
    return str(kind)


def _parse_topic(payload: object) -> str:
    topic = payload.get("topic") if isinstance(payload, dict) else None
    label = " ".join(topic.split()).strip(" .\"'") if isinstance(topic, str) else ""
    if not label or len(label) > 60:
        raise ValueError("No usable topic")
    return label[:1].upper() + label[1:]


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
