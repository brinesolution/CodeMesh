import json
import logging
import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from uuid import uuid4

from app.config import Settings
from app.context.extraction import extract_durable_memory, historical_project_changes
from app.context.notes import covered_by, revises, similarity
from app.context.relevance import references_overview, references_pending_work, score_documents
from app.context.schemas import (
    MEMORY_ITEMS_CEILING,
    SUMMARY_CHARS_CEILING,
    ContextAnalysis,
    MemoryCategory,
    MemoryChange,
    MemoryItem,
    MemoryUpdate,
    SessionContextState,
    StructuredMemory,
    SummaryUpdate,
)
from app.context.text import truncate_middle
from app.context.tokens import estimate_tokens
from app.persistence.repository import ChatRepository
from app.persistence.tables import ChatMessage

logger = logging.getLogger(__name__)

SUMMARY_MESSAGE_CHARS = 1500  # longer messages are shortened in the middle for the summarizer
SUMMARY_BATCH_MIN_TOKENS = 700


@dataclass(frozen=True)
class SummaryBatch:
    messages: list[ChatMessage]
    through_message_id: int

    @property
    def lines(self) -> list[str]:
        return [
            f"{item.role}: {truncate_middle(item.content, SUMMARY_MESSAGE_CHARS)}"
            for item in self.messages
        ]


ITEM_CATEGORIES = ("facts", "decisions", "constraints", "preferences", "open_tasks")


@dataclass(frozen=True)
class MemoryEventData:
    memory_id: str
    category: str
    event_type: str
    old_value: str | None
    new_value: str | None
    source_message_id: int | None = None


def _with_moved_deadline(goal: str, events: list[MemoryEventData]) -> str:
    """The goal with its date replaced when the user moved exactly that deadline."""
    for event in events:
        if event.memory_id != "project-deadline" or not (event.old_value and event.new_value):
            continue
        old_date = event.old_value.rpartition(" = ")[2].rstrip(".")
        new_date = event.new_value.rpartition(" = ")[2].rstrip(".")
        if old_date and new_date:
            goal = goal.replace(old_date, new_date)
    return goal


class ContextMemoryService:
    """Deterministic storage, bounding, and application of Router-derived context."""

    _TRIVIAL_MESSAGES = {
        "thanks",
        "thank you",
        "okay",
        "ok",
        "continue",
        "nice",
        "hello",
        "hi",
        "yes",
        "no",
    }

    def __init__(self, repository: ChatRepository, settings: Settings) -> None:
        self.repository = repository
        self.settings = settings

    def get(self, session_id: str) -> SessionContextState:
        row = self.repository.get_session_context(session_id)
        if row is None:
            return SessionContextState()
        return SessionContextState(
            summary=(row.summary or "")[:SUMMARY_CHARS_CEILING],
            summary_through_message_id=row.summary_through_message_id,
            memory=self._load_memory(session_id, row.memory_json),
            current_topic=row.current_topic,
            updated_at=row.updated_at.isoformat() if row.updated_at else None,
            version=max(1, row.version),
            last_router_model=row.last_router_model,
            last_memory_model=row.last_memory_model,
            last_summary_model=row.last_summary_model,
        )

    @staticmethod
    def _load_memory(session_id: str, stored: str | None) -> StructuredMemory:
        """Read stored memory, keeping every readable item when part of the record is damaged.

        The next update saves what was read here, so returning nothing would erase everything.
        """
        try:
            return StructuredMemory.model_validate_json(stored or "{}")
        except ValueError:
            logger.warning("stored_memory_damaged session_id=%s", session_id)
        try:
            raw = json.loads(stored or "{}")
        except ValueError:
            return StructuredMemory()
        memory = StructuredMemory()
        if not isinstance(raw, dict):
            return memory
        for category in ITEM_CATEGORIES:
            values = raw.get(category)
            for value in values[-MEMORY_ITEMS_CEILING:] if isinstance(values, list) else []:
                try:
                    getattr(memory, category).append(MemoryItem.model_validate(value))
                except ValueError:
                    continue
        topics, goal = raw.get("topics"), raw.get("current_goal")
        if isinstance(topics, list):
            memory.topics = [item for item in topics if isinstance(item, str)][
                -MEMORY_ITEMS_CEILING:
            ]
        memory.current_goal = goal[:400] if isinstance(goal, str) else None
        return memory

    def replace(
        self, session_id: str, state: SessionContextState, events: list[MemoryEventData]
    ) -> None:
        """Swap in a completely re-derived context and its history in one transaction."""
        self.repository.replace_session_context(
            session_id,
            context=self._row_values(state),
            events=[
                {
                    "memory_id": event.memory_id,
                    "category": event.category,
                    "event_type": event.event_type,
                    "old_value": event.old_value,
                    "new_value": event.new_value,
                    "source_message_id": event.source_message_id,
                }
                for event in events
            ],
        )

    def record_analysis(
        self, session_id: str, analysis: ContextAnalysis, router_model: str | None
    ) -> SessionContextState:
        return self._save(
            session_id, self.with_analysis(self.get(session_id), analysis, router_model)
        )

    @staticmethod
    def with_analysis(
        state: SessionContextState, analysis: ContextAnalysis, router_model: str | None
    ) -> SessionContextState:
        return state.model_copy(
            update={
                "current_topic": analysis.topic or state.current_topic,
                "last_router_model": router_model or state.last_router_model,
                "version": state.version + 1,
            }
        )

    def apply_memory_update(
        self,
        session_id: str,
        update: MemoryUpdate,
        *,
        source_message_id: int,
        router_model: str | None,
        source_text: str | None = None,
    ) -> SessionContextState:
        state = self.get(session_id)
        updated, events = self.with_memory_update(
            state,
            update,
            source_message_id=source_message_id,
            router_model=router_model,
            source_text=source_text,
        )
        if updated is state:
            return state
        saved = self._save(session_id, updated)
        for event in events:
            self.repository.add_memory_event(
                session_id,
                memory_id=event.memory_id,
                category=event.category,
                event_type=event.event_type,
                old_value=event.old_value,
                new_value=event.new_value,
                source_message_id=event.source_message_id,
            )
        return saved

    def with_memory_update(
        self,
        state: SessionContextState,
        update: MemoryUpdate,
        *,
        source_message_id: int,
        router_model: str | None,
        source_text: str | None = None,
    ) -> tuple[SessionContextState, list[MemoryEventData]]:
        """The state after ``update`` plus what changed; the same state when nothing did."""
        if self.is_trivial(source_text):
            return state, []

        deterministic = extract_durable_memory(
            source_text or "",
            current_topic=state.current_topic,
            known_topics=state.memory.topics,
        )
        if deterministic.memory_worthy:
            known = list(deterministic.changes)
            if deterministic.current_goal:
                # Shown as the goal already; not a second time as a decision.
                known.append(MemoryChange(category="facts", text=deterministic.current_goal))
            proposed = [
                change
                for change in update.changes
                if change.id or change.key or not covered_by(change, known)
            ]
            update = MemoryUpdate(
                changes=[*proposed, *deterministic.changes],
                current_goal=update.current_goal or deterministic.current_goal,
                memory_worthy=True,
            )
        if not update.memory_worthy:
            return state, []

        memory = state.memory.model_copy(deep=True)
        events: list[MemoryEventData] = []
        revision = revises(source_text)
        for change in update.changes:
            event = self._apply_change(
                memory, change, source_message_id, revision=revision
            )
            if event is not None:
                events.append(replace(event, source_message_id=source_message_id))
        goal = deterministic.current_goal
        if goal and not deterministic.goal_explicit and memory.current_goal:
            goal = None  # a weak "implement ..." signal must not replace an explicit goal
        elif not goal and update.current_goal and self._has_explicit_goal_signal(source_text):
            goal = update.current_goal
        if goal and goal.strip():
            memory.current_goal = goal.strip()[:400]
        elif memory.current_goal:
            memory.current_goal = _with_moved_deadline(memory.current_goal, events)
        self._cap_memory(memory)
        updated = state.model_copy(
            update={
                "memory": memory,
                "last_memory_model": router_model or state.last_memory_model,
                "last_router_model": router_model or state.last_router_model,
                "version": state.version + 1,
            }
        )
        return updated, events

    # ---- edits made by the user ----------------------------------------------------------------

    def add_item(self, session_id: str, category: MemoryCategory, text: str) -> MemoryItem | None:
        """Store a note the user typed; ``None`` when the same note is already there."""
        state = self.get(session_id)
        memory = state.memory.model_copy(deep=True)
        items: list[MemoryItem] = getattr(memory, category)
        if any(self._normalize(item.text) == self._normalize(text) for item in items):
            return None
        item = MemoryItem(text=text)
        items.append(item)
        self._cap_memory(memory)
        self._save_edit(session_id, state, memory, item.id, category, "created", None, text)
        return item

    def edit_item(self, session_id: str, item_id: str, text: str) -> bool:
        state = self.get(session_id)
        memory = state.memory.model_copy(deep=True)
        for category in ITEM_CATEGORIES:
            for item in getattr(memory, category):
                if item.id != item_id:
                    continue
                before = item.text
                if before != text:
                    item.text = text
                    item.updated_at = datetime.now(UTC).isoformat()
                    self._save_edit(
                        session_id, state, memory, item_id, category, "updated", before, text
                    )
                return True
        return False

    def delete_item(self, session_id: str, item_id: str) -> bool:
        state = self.get(session_id)
        memory = state.memory.model_copy(deep=True)
        for category in ITEM_CATEGORIES:
            items: list[MemoryItem] = getattr(memory, category)
            removed = next((item for item in items if item.id == item_id), None)
            if removed is not None:
                setattr(memory, category, [item for item in items if item is not removed])
                self._save_edit(
                    session_id, state, memory, item_id, category, "removed", removed.text, None
                )
                return True
        return False

    def set_goal(self, session_id: str, goal: str | None) -> None:
        state = self.get(session_id)
        memory = state.memory.model_copy(deep=True, update={"current_goal": goal})
        self._save(
            session_id,
            state.model_copy(update={"memory": memory, "version": state.version + 1}),
        )

    def delete_topic(self, session_id: str, topic: str) -> bool:
        state = self.get(session_id)
        if topic not in state.memory.topics:
            return False
        memory = state.memory.model_copy(deep=True)
        memory.topics = [item for item in memory.topics if item != topic]
        self._save_edit(
            session_id,
            state,
            memory,
            f"topic:{self._normalize(topic)}"[:64],
            "topics",
            "removed",
            topic,
            None,
        )
        return True

    def _save_edit(
        self,
        session_id: str,
        state: SessionContextState,
        memory: StructuredMemory,
        memory_id: str,
        category: str,
        event_type: str,
        old_value: str | None,
        new_value: str | None,
    ) -> None:
        self._save(
            session_id,
            state.model_copy(update={"memory": memory, "version": state.version + 1}),
        )
        self.repository.add_memory_event(
            session_id,
            memory_id=memory_id,
            category=category,
            event_type=event_type,
            old_value=old_value,
            new_value=new_value,
            source_message_id=None,
        )

    def apply_summary_update(
        self,
        session_id: str,
        update: SummaryUpdate,
        *,
        through_message_id: int,
        router_model: str | None,
    ) -> SessionContextState:
        updated = self.with_summary_update(
            self.get(session_id),
            update,
            through_message_id=through_message_id,
            router_model=router_model,
            history=historical_project_changes(
                self.repository.user_message_contents(session_id)
            ),
        )
        return self._save(session_id, updated)

    def with_summary_update(
        self,
        state: SessionContextState,
        update: SummaryUpdate,
        *,
        through_message_id: int,
        router_model: str | None,
        history: list[str],
    ) -> SessionContextState:
        previous = state.summary.split("\nHISTORICAL PROJECT CHANGES:", 1)[0].strip()
        summary = update.summary.strip()
        if len(previous) >= 400 and len(summary) < len(previous) / 4:
            # A small model sometimes returns only the newest part. Keep what was known before.
            combined = f"{previous}\n{summary}".strip()
            if len(combined) <= self.settings.summary_max_chars:
                summary = combined
        summary = summary[: self.settings.summary_max_chars]
        if history:
            base_summary = summary.split("\nHISTORICAL PROJECT CHANGES:", 1)[0].rstrip()
            history_section = "\nHISTORICAL PROJECT CHANGES:\n" + "\n".join(
                f"- {item}" for item in history
            )
            available = max(0, self.settings.summary_max_chars - len(history_section))
            summary = f"{base_summary[:available].rstrip()}{history_section}".strip()
        return state.model_copy(
            update={
                "summary": summary,
                "summary_through_message_id": through_message_id,
                "last_summary_model": router_model or state.last_summary_model,
                "last_router_model": router_model or state.last_router_model,
                "version": state.version + 1,
            }
        )

    def summary_batch(
        self, session_id: str, state: SessionContextState | None = None
    ) -> SummaryBatch | None:
        """The oldest messages that left the recent window and are not summarized yet.

        Bounded so that a backlog (a long chat, or an earlier failed summary) still fits the
        summarizer's context window; the rest follows after later turns.
        """
        if self.repository.count_user_messages(session_id) < self.settings.summary_trigger_turns:
            return None
        state = state or self.get(session_id)
        # Only the not-yet-summarized tail is loaded, so the cost per turn stays flat.
        unsummarized = self.repository.messages_after(session_id, state.summary_through_message_id)
        recent_message_count = self.settings.context_turns * 2
        if len(unsummarized) <= recent_message_count:
            return None
        candidates = unsummarized[:-recent_message_count]
        if len(candidates) < 2:
            return None
        # What the summarizer's window leaves after its reply and the instructions.
        budget = max(
            SUMMARY_BATCH_MIN_TOKENS,
            self.settings.structured_num_ctx - 1300 - estimate_tokens(state.summary),
        )
        selected: list[ChatMessage] = []
        for message in candidates:
            budget -= estimate_tokens(truncate_middle(message.content, SUMMARY_MESSAGE_CHARS))
            if budget < 0 and len(selected) >= 2:
                break
            selected.append(message)
        return SummaryBatch(selected, selected[-1].id)

    _CATEGORY_WEIGHT = {
        "constraints": 1.5,
        "decisions": 1.2,
        "open_tasks": 1.0,
        "preferences": 1.0,
        "facts": 0.8,
    }
    _MANY_ITEMS = 12

    def memory_items_for_context(
        self,
        state: SessionContextState,
        analysis: ContextAnalysis,
        *,
        include_all: bool = False,
        query: str | None = None,
    ) -> list:
        """Memory items for the specialist prompt, best first.

        Router-selected ids are authoritative when present. Otherwise every item is a candidate
        and is ranked by lexical relevance to ``query``, topic match, category priority
        (constraints and decisions outrank loose facts), and recency; with many items only the
        relevant or high-priority ones are kept. The caller packs the ranked list into its budget.
        """
        entries = [
            (category, item)
            for category in self._CATEGORY_WEIGHT
            for item in getattr(state.memory, category)
        ]
        router_picks = set(analysis.relevant_memory_ids)
        if not router_picks and not (include_all or analysis.requires_history):
            return []
        if not entries:
            return []
        # Router picks are a strong hint, not a filter: a small router often returns a single id
        # even for "summarize the final specification", which would starve the answer.
        broad = references_overview(query or "")

        lexical = score_documents(
            query or "",
            [f"{item.text} {item.key or ''} {item.topic or ''}" for _, item in entries],
        )
        topic = (analysis.topic or state.current_topic or "").strip().lower()
        pending_work = references_pending_work(query or "")
        recency_order = {
            id(item): rank
            for rank, (_, item) in enumerate(sorted(entries, key=lambda e: e[1].updated_at))
        }
        scored: list[tuple[float, bool, object]] = []
        for (category, item), text_score in zip(entries, lexical, strict=True):
            item_topic = (item.topic or "").lower()
            topic_match = bool(
                topic and item_topic and (item_topic in topic or topic in item_topic)
            )
            recency = recency_order[id(item)] / max(1, len(entries) - 1)
            score = (
                text_score
                + self._CATEGORY_WEIGHT[category]
                + (0.6 if topic_match else 0.0)
                + 0.4 * recency
            )
            if category == "open_tasks" and pending_work:
                score += 1.5  # "what remains / what's next" is about exactly these items
            # Pending work is never noise: it is by definition what is still to be done.
            picked = item.id in router_picks
            if picked:
                score += 5.0
            important = (
                picked
                or text_score > 0
                or topic_match
                or category in ("constraints", "decisions", "open_tasks")
            )
            scored.append((score, important, item))
        scored.sort(key=lambda entry: -entry[0])
        if len(scored) > self._MANY_ITEMS and not broad:
            kept = [entry for entry in scored if entry[1]]
            scored = kept or scored[: self._MANY_ITEMS]
        return [item for _, _, item in scored]

    def context_view(self, session_id: str) -> dict[str, object] | None:
        if self.repository.get_session(session_id, include_messages=False) is None:
            return None
        state = self.get(session_id)
        return {
            "summary": state.summary,
            "memory": state.memory.model_dump(mode="json"),
            "recent_context_turns": self.settings.context_turns,
            "summary_through_message_id": state.summary_through_message_id,
            "current_topic": state.current_topic,
            "last_updated": state.updated_at,
            "version": state.version,
            "router_model": state.last_router_model,
            "last_memory_model": state.last_memory_model,
            "last_summary_model": state.last_summary_model,
        }

    @classmethod
    def is_trivial(cls, text: str | None) -> bool:
        normalized = re.sub(r"\s+", " ", (text or "").strip().lower()).strip(".!?")
        return normalized in cls._TRIVIAL_MESSAGES

    def _apply_change(
        self,
        memory: StructuredMemory,
        change: MemoryChange,
        source_message_id: int,
        *,
        revision: bool = False,
    ) -> MemoryEventData | None:
        if change.category == "topics":
            if change.action == "remove":
                if change.text not in memory.topics:
                    return None
                memory.topics = [topic for topic in memory.topics if topic != change.text]
                return MemoryEventData(
                    memory_id=f"topic:{self._normalize(change.text)}",
                    category=change.category,
                    event_type="removed",
                    old_value=change.text,
                    new_value=None,
                )
            elif change.text not in memory.topics:
                memory.topics.append(change.text[:120])
                return MemoryEventData(
                    memory_id=f"topic:{self._normalize(change.text)}",
                    category=change.category,
                    event_type="created",
                    old_value=None,
                    new_value=change.text[:120],
                )
            return None

        items = getattr(memory, change.category)
        target_id = change.id or change.replaces
        target_index = next(
            (index for index, item in enumerate(items) if target_id and item.id == target_id),
            None,
        )
        if target_index is None and change.key:
            target_index = next(
                (
                    index
                    for index, item in enumerate(items)
                    if (item.key or self._inferred_key(change.category, item.text)) == change.key
                ),
                None,
            )
        if change.action == "remove":
            if target_index is None:
                return None
            old_item = items[target_index]
            setattr(memory, change.category, [item for item in items if item.id != old_item.id])
            return MemoryEventData(
                memory_id=old_item.id,
                category=change.category,
                event_type="removed",
                old_value=old_item.text,
                new_value=None,
            )
        normalized = self._normalize(change.text)
        duplicate_index = next(
            (index for index, item in enumerate(items) if self._normalize(item.text) == normalized),
            None,
        )
        if target_index is None and duplicate_index is not None:
            return None
        if target_index is None and duplicate_index is None:
            target_index = self._find_conflict_index(change.category, items, change.text)
            if target_index is None and revision and not (change.id or change.key):
                target_index = self._restated_index(items, change.text)
        old_item = items[target_index] if target_index is not None else None
        item_id = old_item.id if old_item is not None else change.id or uuid4().hex
        item = {
            "id": item_id,
            "key": change.key or self._inferred_key(change.category, change.text),
            "text": change.text.strip(),
            "source_message_id": source_message_id,
            "updated_at": datetime.now(UTC).isoformat(),
            "topic": change.topic,
        }
        if target_index is not None and old_item is not None:
            items[target_index] = type(items[target_index]).model_validate(item)
            if self._normalize(old_item.text) == normalized:
                return None
            return MemoryEventData(
                memory_id=item_id,
                category=change.category,
                event_type="updated",
                old_value=old_item.text,
                new_value=change.text.strip(),
            )
        items.append(MemoryItem.model_validate(item))
        return MemoryEventData(
            memory_id=item_id,
            category=change.category,
            event_type="created",
            old_value=None,
            new_value=change.text.strip(),
        )

    def _find_conflict_index(self, category: str, items: list, text: str) -> int | None:
        if category not in {"decisions", "constraints", "preferences"}:
            return None
        lowered = self._normalize(text)
        if " instead of " in lowered:
            _, old_choice = lowered.split(" instead of ", 1)
            old_choice = old_choice.strip(" .!?\"")
            if old_choice:
                for index, item in enumerate(items):
                    if old_choice in self._normalize(item.text):
                        return index
        return None

    @staticmethod
    def _restated_index(items: list[MemoryItem], text: str) -> int | None:
        """The one stored item that ``text`` repeats with a different value.

        Used only when the user says something changed: "chapter 1 has 20 pages" and "chapter 2
        has 20 pages" are just as similar, but both are true.
        """
        close = [index for index, item in enumerate(items) if similarity(text, item.text) >= 0.6]
        return close[0] if len(close) == 1 else None

    @staticmethod
    def _inferred_key(category: str, text: str) -> str | None:
        normalized = re.sub(r"\s+", " ", text.strip().lower())
        if category == "decisions" and normalized.startswith("database ="):
            return "project.database"
        if category == "facts" and normalized.startswith("project budget ="):
            return "project.total_budget"
        return None

    def _cap_memory(self, memory: StructuredMemory) -> None:
        for category in ITEM_CATEGORIES:
            limit = getattr(self.settings, f"memory_max_{category}")
            setattr(memory, category, getattr(memory, category)[-limit:])
        memory.topics = memory.topics[-self.settings.memory_max_topics :]

    @staticmethod
    def _row_values(state: SessionContextState) -> dict[str, object]:
        return {
            "summary": state.summary,
            "summary_through_message_id": state.summary_through_message_id,
            "memory_json": state.memory.model_dump_json(),
            "current_topic": state.current_topic,
            "version": state.version,
            "last_router_model": state.last_router_model,
            "last_memory_model": state.last_memory_model,
            "last_summary_model": state.last_summary_model,
        }

    def _save(self, session_id: str, state: SessionContextState) -> SessionContextState:
        saved = self.repository.save_session_context(session_id, **self._row_values(state))
        if saved is not None and saved.updated_at is not None:
            return state.model_copy(update={"updated_at": saved.updated_at.isoformat()})
        return state

    @staticmethod
    def _normalize(text: str) -> str:
        return re.sub(r"\s+", " ", text.strip().lower()).rstrip(".!?")

    @staticmethod
    def _has_explicit_goal_signal(text: str | None) -> bool:
        lowered = (text or "").lower()
        return any(marker in lowered for marker in ("current goal", "goal is", "we need to"))
