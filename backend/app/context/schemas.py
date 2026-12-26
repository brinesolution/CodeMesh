from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.routing.schema import ExpertRoute


class ContextIntelligenceSettings(BaseModel):
    """Stored application-level switches controlling shared context behavior."""

    shared_context_enabled: bool = True
    recent_context_enabled: bool = True
    structured_memory_enabled: bool = True
    rolling_summary_enabled: bool = True
    reference_resolution_enabled: bool = True
    smart_context_analysis_enabled: bool = True
    historical_changes_enabled: bool = True


class ContextSettingsPatch(BaseModel):
    shared_context_enabled: bool | None = None
    recent_context_enabled: bool | None = None
    structured_memory_enabled: bool | None = None
    rolling_summary_enabled: bool | None = None
    reference_resolution_enabled: bool | None = None
    smart_context_analysis_enabled: bool | None = None
    historical_changes_enabled: bool | None = None


class ContextSettingsResponse(ContextIntelligenceSettings):
    effective: ContextIntelligenceSettings

MemoryCategory = Literal["facts", "decisions", "constraints", "preferences", "open_tasks"]
MemoryChangeCategory = Literal[
    "facts", "decisions", "constraints", "preferences", "open_tasks", "topics"
]


TOPIC_CHARS = 120
# Schema ceilings match the highest value each `Settings` limit accepts. The configured limit does
# the trimming; a lower ceiling here would make a stored record unreadable instead of shorter.
MEMORY_ITEMS_CEILING = 100
SUMMARY_CHARS_CEILING = 20000


def _timestamp() -> str:
    return datetime.now(UTC).isoformat()


def _clip_topic(value: object) -> object:
    """A model that writes a sentence as the topic should not invalidate the whole update."""
    return (value.strip()[:TOPIC_CHARS] or None) if isinstance(value, str) else value


Topic = Annotated[str | None, BeforeValidator(_clip_topic)]


class MemoryItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: uuid4().hex, min_length=1, max_length=64)
    key: str | None = Field(default=None, max_length=120)
    text: str = Field(min_length=1, max_length=400)
    source_message_id: int | None = None
    updated_at: str = Field(default_factory=_timestamp, max_length=50)
    topic: Topic = None


class StructuredMemory(BaseModel):
    model_config = ConfigDict(extra="ignore")

    facts: list[MemoryItem] = Field(default_factory=list, max_length=MEMORY_ITEMS_CEILING)
    decisions: list[MemoryItem] = Field(default_factory=list, max_length=MEMORY_ITEMS_CEILING)
    constraints: list[MemoryItem] = Field(default_factory=list, max_length=MEMORY_ITEMS_CEILING)
    preferences: list[MemoryItem] = Field(default_factory=list, max_length=MEMORY_ITEMS_CEILING)
    current_goal: str | None = Field(default=None, max_length=400)
    open_tasks: list[MemoryItem] = Field(default_factory=list, max_length=MEMORY_ITEMS_CEILING)
    topics: list[str] = Field(default_factory=list, max_length=MEMORY_ITEMS_CEILING)

    def is_empty(self) -> bool:
        return not any(
            (
                self.facts,
                self.decisions,
                self.constraints,
                self.preferences,
                self.current_goal,
                self.open_tasks,
                self.topics,
            )
        )


class SessionContextState(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary: str = Field(default="", max_length=SUMMARY_CHARS_CEILING)
    summary_through_message_id: int | None = None
    memory: StructuredMemory = Field(default_factory=StructuredMemory)
    current_topic: Topic = None
    updated_at: str | None = None
    version: int = Field(default=1, ge=1)
    last_router_model: str | None = None
    last_memory_model: str | None = None
    last_summary_model: str | None = None


class ContextAnalysis(BaseModel):
    model_config = ConfigDict(extra="ignore")

    expert: ExpertRoute | None = None
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    topic: Topic = None
    requires_history: bool = False
    requires_summary: bool = False
    reference_detected: bool = False
    relevant_memory_ids: list[str] = Field(default_factory=list, max_length=24)
    recent_turns_needed: int = Field(default=0, ge=0, le=12)
    memory_worthy: bool = False


class MemoryChange(BaseModel):
    model_config = ConfigDict(extra="ignore")

    category: MemoryChangeCategory
    text: str = Field(min_length=1, max_length=400)
    action: Literal["add", "update", "remove"] = "add"
    id: str | None = Field(default=None, max_length=64)
    replaces: str | None = Field(default=None, max_length=64)
    key: str | None = Field(default=None, max_length=120)
    topic: Topic = None


class MemoryUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    changes: list[MemoryChange] = Field(default_factory=list, max_length=64)
    current_goal: str | None = Field(default=None, max_length=400)
    # False for a goal inferred from a weak signal; it never replaces an existing goal.
    goal_explicit: bool = True
    memory_worthy: bool = True


NoteText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class MemoryItemCreate(BaseModel):
    category: MemoryCategory
    text: NoteText


class MemoryItemEdit(BaseModel):
    text: NoteText


class GoalEdit(BaseModel):
    goal: NoteText | None


class SummaryUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary: str = Field(default="", max_length=SUMMARY_CHARS_CEILING)
    summary_through_message_id: int | None = None


class SpecialistContext(BaseModel):
    summary: str = ""
    relevant_memory: list[MemoryItem] = Field(default_factory=list)
    recent_messages: list[dict[str, str]] = Field(default_factory=list)
    recent_message_ids: list[int] = Field(default_factory=list)
    recalled_messages: list[dict[str, str]] = Field(default_factory=list)
    recalled_message_ids: list[int] = Field(default_factory=list)
    current_goal: str | None = None
    open_tasks: list[str] = Field(default_factory=list)
    historical_changes: list[str] = Field(default_factory=list)
    current_message: str

    def to_messages(self, system_prompt: str) -> list[dict[str, str]]:
        messages = [{"role": "system", "content": system_prompt}]
        # Background context (summary, memory, recalled messages) goes into ONE system block ahead
        # of the dialogue instead of several interleaved system messages.
        blocks: list[str] = []
        if self.summary:
            blocks.append(f"SESSION SUMMARY:\n{self.summary}")
        if self.relevant_memory:
            memory_text = "\n".join(f"- {item.text}" for item in self.relevant_memory)
            blocks.append(f"RELEVANT SHARED MEMORY (the user said):\n{memory_text}")
        if self.recalled_messages:
            recalled = "\n".join(
                f"[{item['role']}] {item['content']}" for item in self.recalled_messages
            )
            blocks.append(
                "RELEVANT EARLIER MESSAGES (older than the recent turns, retrieved because "
                f"they relate to the current request):\n{recalled}"
            )
        if blocks:
            messages.append(
                {
                    "role": "system",
                    "content": (
                        "SHARED CONVERSATION CONTEXT (from earlier turns; rely on it and never "
                        "claim you cannot remember earlier turns):\n\n" + "\n\n".join(blocks)
                    ),
                }
            )
        messages.extend(self.recent_messages)
        # The goal and the project change history sit directly before the request they apply to.
        # Measured live: when they were moved to the front of the prompt, a small specialist
        # stopped using them (a "what changed historically?" answer dropped the language change).
        focus: list[str] = []
        if self.current_goal:
            focus.append(f"CURRENT PROJECT GOAL:\n{self.current_goal}")
        if self.open_tasks:
            tasks = "\n".join(f"- {task}" for task in self.open_tasks)
            focus.append(
                f"OPEN TASKS (planned work that is not done yet):\n{tasks}\n"
                "When asked about remaining or planned work, do these."
            )
        if self.historical_changes:
            history = "\n".join(f"- {item}" for item in self.historical_changes)
            focus.append(
                f"HISTORICAL PROJECT CHANGES:\n{history}\n"
                "Answer historical questions from this context."
            )
        if focus:
            messages.append({"role": "system", "content": "\n\n".join(focus)})
        messages.append({"role": "user", "content": self.current_message})
        return messages
