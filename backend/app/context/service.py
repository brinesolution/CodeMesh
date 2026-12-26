import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from app.config import Settings
from app.context.extraction import extract_durable_memory, historical_project_changes
from app.context.relevance import references_overview, references_pending_work, score_documents
from app.context.schemas import (
    ContextAnalysis,
    MemoryChange,
    MemoryUpdate,
    SessionContextState,
    StructuredMemory,
    SummaryUpdate,
)
from app.persistence.repository import ChatRepository
from app.persistence.tables import ChatMessage


@dataclass(frozen=True)
class SummaryBatch:
    messages: list[ChatMessage]
    through_message_id: int


@dataclass(frozen=True)
class MemoryEventData:
    memory_id: str
    category: str
    event_type: str
    old_value: str | None
    new_value: str | None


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
        try:
            memory = StructuredMemory.model_validate_json(row.memory_json or "{}")
        except (ValueError, TypeError, json.JSONDecodeError):
            memory = StructuredMemory()
        return SessionContextState(
            summary=row.summary or "",
            summary_through_message_id=row.summary_through_message_id,
            memory=memory,
            current_topic=row.current_topic,
            updated_at=row.updated_at.isoformat() if row.updated_at else None,
            version=max(1, row.version),
            last_router_model=row.last_router_model,
            last_memory_model=row.last_memory_model,
            last_summary_model=row.last_summary_model,
        )

    def reset(self, session_id: str) -> SessionContextState:
        """Clear only derived context; the raw messages remain untouched."""
        state = SessionContextState()
        return self._save(session_id, state)

    def record_analysis(
        self, session_id: str, analysis: ContextAnalysis, router_model: str | None
    ) -> SessionContextState:
        state = self.get(session_id)
        updated = state.model_copy(
            update={
                "current_topic": analysis.topic or state.current_topic,
                "last_router_model": router_model or state.last_router_model,
                "version": state.version + 1,
            }
        )
        return self._save(session_id, updated)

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
        if self.is_trivial(source_text):
            return state

        deterministic = extract_durable_memory(
            source_text or "",
            current_topic=state.current_topic,
            known_topics=state.memory.topics,
        )
        if deterministic.memory_worthy:
            update = MemoryUpdate(
                changes=[*update.changes, *deterministic.changes],
                current_goal=update.current_goal or deterministic.current_goal,
                memory_worthy=True,
            )
        if not update.memory_worthy:
            return state

        memory = state.memory.model_copy(deep=True)
        events: list[MemoryEventData] = []
        for change in update.changes:
            event = self._apply_change(memory, change, source_message_id)
            if event is not None:
                events.append(event)
        goal = deterministic.current_goal
        if goal and not deterministic.goal_explicit and memory.current_goal:
            goal = None  # a weak "implement ..." signal must not replace an explicit goal
        elif not goal and update.current_goal and self._has_explicit_goal_signal(source_text):
            goal = update.current_goal
        if goal and goal.strip():
            memory.current_goal = goal.strip()[:400]
        self._cap_memory(memory)
        updated = state.model_copy(
            update={
                "memory": memory,
                "last_memory_model": router_model or state.last_memory_model,
                "last_router_model": router_model or state.last_router_model,
                "version": state.version + 1,
            }
        )
        saved = self._save(session_id, updated)
        for event in events:
            self.repository.add_memory_event(
                session_id,
                memory_id=event.memory_id,
                category=event.category,
                event_type=event.event_type,
                old_value=event.old_value,
                new_value=event.new_value,
                source_message_id=source_message_id,
            )
        return saved

    def apply_summary_update(
        self,
        session_id: str,
        update: SummaryUpdate,
        *,
        through_message_id: int,
        router_model: str | None,
    ) -> SessionContextState:
        state = self.get(session_id)
        summary = update.summary.strip()[: self.settings.summary_max_chars]
        history = historical_project_changes(self.repository.user_message_contents(session_id))
        if history:
            base_summary = summary.split("\nHISTORICAL PROJECT CHANGES:", 1)[0].rstrip()
            history_section = "\nHISTORICAL PROJECT CHANGES:\n" + "\n".join(
                f"- {item}" for item in history
            )
            available = max(0, self.settings.summary_max_chars - len(history_section))
            summary = f"{base_summary[:available].rstrip()}{history_section}".strip()
        updated = state.model_copy(
            update={
                "summary": summary,
                "summary_through_message_id": through_message_id,
                "last_summary_model": router_model or state.last_summary_model,
                "last_router_model": router_model or state.last_router_model,
                "version": state.version + 1,
            }
        )
        return self._save(session_id, updated)

    def summary_batch(self, session_id: str) -> SummaryBatch | None:
        if self.repository.count_user_messages(session_id) < self.settings.summary_trigger_turns:
            return None
        state = self.get(session_id)
        # Only the not-yet-summarized tail is loaded, so the cost per turn stays flat.
        unsummarized = self.repository.messages_after(session_id, state.summary_through_message_id)
        recent_message_count = self.settings.context_turns * 2
        if len(unsummarized) <= recent_message_count:
            return None
        candidates = unsummarized[:-recent_message_count]
        if len(candidates) < 2:
            return None
        return SummaryBatch(candidates, candidates[-1].id)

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
        if self.repository.get_session(session_id) is None:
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
        self, memory: StructuredMemory, change: MemoryChange, source_message_id: int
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
        items.append(type(items[0]).model_validate(item) if items else _memory_item(item))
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
    def _inferred_key(category: str, text: str) -> str | None:
        normalized = re.sub(r"\s+", " ", text.strip().lower())
        if category == "decisions" and normalized.startswith("database ="):
            return "project.database"
        if category == "facts" and normalized.startswith("project budget ="):
            return "project.total_budget"
        return None

    def _cap_memory(self, memory: StructuredMemory) -> None:
        for category in ("facts", "decisions", "constraints", "preferences", "open_tasks"):
            limit = getattr(self.settings, f"memory_max_{category}")
            setattr(memory, category, getattr(memory, category)[-limit:])
        memory.topics = memory.topics[-self.settings.memory_max_topics :]

    def _save(self, session_id: str, state: SessionContextState) -> SessionContextState:
        saved = self.repository.save_session_context(
            session_id,
            summary=state.summary,
            summary_through_message_id=state.summary_through_message_id,
            memory_json=state.memory.model_dump_json(),
            current_topic=state.current_topic,
            version=state.version,
            last_router_model=state.last_router_model,
            last_memory_model=state.last_memory_model,
            last_summary_model=state.last_summary_model,
        )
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


def _memory_item(values: dict[str, object]):
    from app.context.schemas import MemoryItem

    if values.get("id") is None:
        values = {key: value for key, value in values.items() if key != "id"}
    return MemoryItem.model_validate(values)
