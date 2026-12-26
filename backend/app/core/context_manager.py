from dataclasses import dataclass

from app.config import Settings
from app.context.extraction import historical_project_changes
from app.context.relevance import best_matches, references_pending_work
from app.context.schemas import ContextAnalysis, ContextIntelligenceSettings, SpecialistContext
from app.context.service import ContextMemoryService
from app.persistence.repository import ChatRepository
from app.persistence.tables import ChatMessage

# Share of the (per-expert) context budget each shared-context section may use. Without caps a
# long rolling summary could consume the whole budget and leave no room for recent turns.
SUMMARY_SHARE = 0.35
MEMORY_SHARE = 0.25
RECALL_SHARE = 0.20
MEMORY_CHAR_CEILING = 5000
RECALL_SCAN_LIMIT = 400  # most recent messages searched for relevant older turns
RECALL_MAX_MESSAGES = 3
RECALL_MESSAGE_CHARS = 700
MIN_MESSAGE_CHARS = 800  # per-message cap never drops below this


def truncate_middle(text: str, limit: int) -> str:
    """Keep the start and end of an oversized message instead of dropping it entirely."""
    if limit <= 0 or len(text) <= limit:
        return text
    omitted = len(text) - limit
    marker = f"\n…[{omitted} characters omitted]…\n"
    keep = max(0, limit - len(marker))
    head = int(keep * 0.6)
    tail = keep - head
    return f"{text[:head]}{marker}{text[len(text) - tail :] if tail else ''}"


def _fit_summary(summary: str, cap: int) -> str:
    if len(summary) <= cap:
        return summary
    cut = summary[:cap]
    sentence_end = max(cut.rfind(". "), cut.rfind(".\n"))
    if sentence_end > cap * 0.5:
        return cut[: sentence_end + 1]
    return cut.rstrip() + "…"


def normalize_dialogue(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    """Make the history a valid alternating dialogue.

    Failed or interrupted turns leave consecutive same-role messages (for example two user
    prompts in a row), and a windowed history can start with an assistant reply. Chat templates of
    many small models expect user/assistant alternation starting with the user, so merge runs of
    the same role and drop a leading assistant message.
    """
    merged: list[dict[str, str]] = []
    for message in messages:
        if merged and merged[-1]["role"] == message["role"]:
            merged[-1] = {
                "role": message["role"],
                "content": f"{merged[-1]['content']}\n\n{message['content']}",
            }
        else:
            merged.append(dict(message))
    while merged and merged[0]["role"] != "user":
        merged.pop(0)
    return merged


@dataclass(frozen=True)
class _Recall:
    messages: list[ChatMessage]
    chars: int


class ContextManager:
    def __init__(
        self,
        repository: ChatRepository,
        context_turns: int,
        *,
        settings: Settings | None = None,
        memory_service: ContextMemoryService | None = None,
    ) -> None:
        self.repository = repository
        self.context_turns = context_turns
        self.settings = settings or Settings(context_turns=context_turns)
        self.memory_service = memory_service or ContextMemoryService(repository, self.settings)

    def build_context(self, session_id: str, char_limit: int) -> list[dict[str, str]]:
        messages = self.repository.recent_messages(session_id, self.context_turns * 2)
        selected: list[dict[str, str]] = []
        used = 0
        for message in messages:
            if used + len(message.content) > char_limit:
                break
            selected.append({"role": message.role, "content": message.content})
            used += len(message.content)
        return selected

    def build_specialist_context(
        self,
        session_id: str,
        char_limit: int,
        current_message: str,
        analysis: ContextAnalysis,
        context_settings: ContextIntelligenceSettings | None = None,
        current_message_id: int | None = None,
    ) -> SpecialistContext:
        intelligence = context_settings or ContextIntelligenceSettings()
        state = self.memory_service.get(session_id)
        current = current_message.strip()
        if not intelligence.shared_context_enabled:
            return SpecialistContext(current_message=current)
        budget = max(0, min(char_limit, self.settings.max_context_chars) - len(current))
        remaining = budget

        summary = ""
        if intelligence.rolling_summary_enabled and state.summary:
            summary = _fit_summary(state.summary, int(budget * SUMMARY_SHARE))
        remaining -= len(summary)

        bounded_memory = []
        if intelligence.structured_memory_enabled:
            selected_memory = self.memory_service.memory_items_for_context(
                state,
                analysis,
                include_all=True,
                query=current,
            )
            memory_cap = min(int(budget * MEMORY_SHARE), MEMORY_CHAR_CEILING, remaining)
            memory_used = 0
            for item in selected_memory:  # already ranked best-first
                if memory_used + len(item.text) > memory_cap:
                    continue  # a long item must not hide shorter, lower-ranked ones
                bounded_memory.append(item)
                memory_used += len(item.text)
            remaining -= memory_used

        window = self.context_turns * 2 if intelligence.recent_context_enabled else 0
        current_ids: set[int] = set()
        if current_message_id is not None:
            # Exact identity: everything before the current prompt. This also leaves out the old
            # answer to that same prompt while it is being regenerated.
            recent_rows = self.repository.recent_messages(
                session_id, window, before_id=current_message_id
            )
        else:
            # One extra row, because the newest one may be the current prompt itself.
            recent_rows = self.repository.recent_messages(session_id, window + 1 if window else 0)
            if (
                recent_rows
                and recent_rows[-1].role == "user"
                and recent_rows[-1].content.strip() == current
            ):
                current_ids.add(recent_rows[-1].id)
                recent_rows = recent_rows[:-1]
            recent_rows = recent_rows[-window:] if window else []

        recall = self._recall(
            session_id,
            current,
            analysis,
            intelligence,
            exclude_ids={m.id for m in recent_rows} | current_ids,
            before_id=current_message_id,
            cap=min(int(budget * RECALL_SHARE), remaining),
        )
        remaining -= recall.chars

        per_message_cap = max(MIN_MESSAGE_CHARS, remaining // 2)
        selected_recent: list[tuple[ChatMessage, str]] = []
        recent_used = 0
        for message in reversed(recent_rows):
            text = truncate_middle(message.content, per_message_cap)
            if recent_used + len(text) > remaining:
                break
            selected_recent.append((message, text))
            recent_used += len(text)
        selected_recent.reverse()
        recent_ids = [message.id for message, _ in selected_recent]
        recent = normalize_dialogue(
            [{"role": message.role, "content": text} for message, text in selected_recent]
        )

        historical_changes = []
        if intelligence.historical_changes_enabled and analysis.reference_detected:
            historical_changes = historical_project_changes(
                self.repository.user_message_contents(session_id)
            )
        return SpecialistContext(
            summary=summary,
            relevant_memory=bounded_memory,
            recent_messages=recent,
            recent_message_ids=recent_ids,
            recalled_messages=[
                {
                    "role": message.role,
                    "content": truncate_middle(message.content, RECALL_MESSAGE_CHARS),
                }
                for message in recall.messages
            ],
            recalled_message_ids=[message.id for message in recall.messages],
            current_goal=(
                state.memory.current_goal if intelligence.structured_memory_enabled else None
            ),
            open_tasks=(
                [item.text for item in state.memory.open_tasks][:8]
                if intelligence.structured_memory_enabled and references_pending_work(current)
                else []
            ),
            historical_changes=historical_changes,
            current_message=current,
        )

    def _recall(
        self,
        session_id: str,
        current: str,
        analysis: ContextAnalysis,
        intelligence: ContextIntelligenceSettings,
        *,
        exclude_ids: set[int],
        before_id: int | None,
        cap: int,
    ) -> _Recall:
        """Older messages (outside the recent window) that look relevant to the current prompt.

        The rolling summary and memory are lossy; this recovers exact details such as a function
        name, a number, or a decision's wording from earlier in a long conversation.
        """
        if (
            cap < 200
            or not intelligence.recent_context_enabled
            or ContextMemoryService.is_trivial(current)
        ):
            return _Recall([], 0)
        candidates = [
            message
            for message in self.repository.recent_messages(
                session_id, RECALL_SCAN_LIMIT, before_id=before_id
            )
            if message.id not in exclude_ids and message.content.strip()
        ]
        if not candidates:
            return _Recall([], 0)
        matches = best_matches(
            current, [message.content for message in candidates], limit=RECALL_MAX_MESSAGES
        )
        chosen: list[ChatMessage] = []
        used = 0
        for index in matches:
            message = candidates[index]
            size = min(len(message.content), RECALL_MESSAGE_CHARS)
            if used + size > cap:
                continue
            chosen.append(message)
            used += size
        chosen.sort(key=lambda message: message.id)  # present in conversation order
        return _Recall(chosen, used)
