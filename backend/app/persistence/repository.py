import json
from collections.abc import Sequence
from datetime import datetime
from uuid import uuid4

from sqlalchemy import and_, delete, func, or_, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.errors import SessionNotFound
from app.persistence.database import build_engine, build_session_factory
from app.persistence.tables import (
    ApplicationSetting,
    Base,
    ChatMessage,
    ChatSession,
    ContextRun,
    MaintenanceRun,
    MemoryEvent,
    SessionContext,
    utcnow,
)

TITLE_CHARS = 72


def title_from(message: str) -> str:
    """A chat's title from its first message: one line, shortened between words."""
    text = " ".join(message.split())
    if len(text) <= TITLE_CHARS:
        return text or "New chat"
    head = text[:TITLE_CHARS]
    # A single long word (a link, a path) has no space to cut at.
    return (head.rsplit(" ", 1)[0] if " " in head else head).rstrip(" .,;:-") + "…"


class ChatRepository:
    def __init__(self, settings) -> None:
        self.engine = build_engine(settings)
        self.session_factory = build_session_factory(settings)
        Base.metadata.create_all(self.engine)

    def create_session(self, preferred_mode: str = "auto", title: str = "New chat") -> ChatSession:
        with self.session_factory() as db:
            item = ChatSession(
                id=str(uuid4()),
                preferred_mode=preferred_mode,
                title=title.strip()[:200] or "New chat",
            )
            item.context = SessionContext(session_id=item.id)
            db.add(item)
            db.commit()
            db.refresh(item)
            return item

    def list_sessions(self, limit: int | None = None) -> list[ChatSession]:
        with self.session_factory() as db:
            statement = select(ChatSession).order_by(ChatSession.updated_at.desc())
            if limit is not None:
                statement = statement.limit(limit)
            return list(db.scalars(statement))

    def check_database(self) -> bool:
        """Return whether a lightweight database readiness probe succeeds."""
        try:
            with self.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return True
        except SQLAlchemyError:
            return False

    def get_session(
        self, session_id: str, *, include_messages: bool = True
    ) -> ChatSession | None:
        with self.session_factory() as db:
            item = db.get(ChatSession, session_id)
            if item is None:
                return None
            if include_messages:
                _ = item.messages
            return item

    def session_message_page(
        self,
        session_id: str,
        *,
        limit: int,
        before_created_at: datetime | None = None,
        before_id: int | None = None,
    ) -> tuple[list[ChatMessage], bool]:
        """Return a chronological page and whether older messages remain."""
        with self.session_factory() as db:
            query = select(ChatMessage).where(ChatMessage.session_id == session_id)
            if before_created_at is not None and before_id is not None:
                query = query.where(
                    or_(
                        ChatMessage.created_at < before_created_at,
                        and_(
                            ChatMessage.created_at == before_created_at,
                            ChatMessage.id < before_id,
                        ),
                    )
                )
            query = query.order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(
                limit + 1
            )
            rows = list(db.scalars(query))
            has_more = len(rows) > limit
            return list(reversed(rows[:limit])), has_more

    def delete_session(self, session_id: str) -> bool:
        with self.session_factory() as db:
            item = db.get(ChatSession, session_id)
            if item is None:
                return False
            db.execute(delete(MaintenanceRun).where(MaintenanceRun.session_id == session_id))
            db.execute(delete(ContextRun).where(ContextRun.session_id == session_id))
            db.execute(delete(MemoryEvent).where(MemoryEvent.session_id == session_id))
            db.delete(item)
            db.commit()
            return True

    def add_message(
        self, session_id: str, *, replaces: Sequence[int] = (), **fields
    ) -> ChatMessage:
        """Store a message, removing the ``replaces`` messages in the same transaction.

        A regenerated answer replaces the old one only once the new one is safely stored.
        """
        with self.session_factory() as db:
            session = db.get(ChatSession, session_id)
            if session is None:
                # SQLite does not enforce the foreign key here, so without this check a chat
                # deleted while it is answering would leave an unreachable message behind.
                raise SessionNotFound("This conversation was deleted.")
            message = ChatMessage(session_id=session_id, **fields)
            db.add(message)
            if replaces:
                db.execute(
                    delete(ChatMessage).where(
                        ChatMessage.session_id == session_id, ChatMessage.id.in_(list(replaces))
                    )
                )
            session.updated_at = utcnow()
            if fields.get("role") == "user" and session.title == "New chat":
                session.title = title_from(fields.get("content", ""))
            db.commit()
            db.refresh(message)
            return message

    def last_turn(self, session_id: str) -> tuple[ChatMessage | None, list[ChatMessage]]:
        """The newest user message and any answers stored after it (oldest first)."""
        with self.session_factory() as db:
            user_message = db.scalar(
                select(ChatMessage)
                .where(ChatMessage.session_id == session_id, ChatMessage.role == "user")
                .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
                .limit(1)
            )
            if user_message is None:
                return None, []
            answers = db.scalars(
                select(ChatMessage)
                .where(
                    ChatMessage.session_id == session_id,
                    ChatMessage.role == "assistant",
                    ChatMessage.id > user_message.id,
                )
                .order_by(ChatMessage.id.asc())
            )
            return user_message, list(answers)

    def recent_messages(
        self, session_id: str, limit: int, *, before_id: int | None = None
    ) -> list[ChatMessage]:
        """The newest ``limit`` messages, oldest first, optionally only those before one id."""
        with self.session_factory() as db:
            query = select(ChatMessage).where(ChatMessage.session_id == session_id)
            if before_id is not None:
                query = query.where(ChatMessage.id < before_id)
            query = query.order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(
                limit
            )
            return list(reversed(list(db.scalars(query))))

    def count_user_messages(self, session_id: str) -> int:
        with self.session_factory() as db:
            return int(
                db.scalar(
                    select(func.count())
                    .select_from(ChatMessage)
                    .where(ChatMessage.session_id == session_id, ChatMessage.role == "user")
                )
                or 0
            )

    def messages_after(self, session_id: str, after_id: int | None) -> list[ChatMessage]:
        """Messages with id greater than ``after_id`` (all when None), oldest first."""
        with self.session_factory() as db:
            query = select(ChatMessage).where(ChatMessage.session_id == session_id)
            if after_id is not None:
                query = query.where(ChatMessage.id > after_id)
            ordered = query.order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
            return list(db.scalars(ordered))

    def count_messages(self, session_id: str, *, through_id: int | None = None) -> int:
        """Number of messages in a session, optionally only those with id <= ``through_id``."""
        with self.session_factory() as db:
            query = (
                select(func.count())
                .select_from(ChatMessage)
                .where(ChatMessage.session_id == session_id)
            )
            if through_id is not None:
                query = query.where(ChatMessage.id <= through_id)
            return int(db.scalar(query) or 0)

    def message_window(
        self, session_id: str, *, head: int, tail: int
    ) -> tuple[list[ChatMessage], int]:
        """The first ``head`` and last ``tail`` messages (oldest first) plus the true total.

        Reads at most ``head + tail`` rows however long the session is.
        """
        total = self.count_messages(session_id)
        if total <= head + tail:
            return self.all_messages(session_id), total
        with self.session_factory() as db:
            ordered = (
                select(ChatMessage)
                .where(ChatMessage.session_id == session_id)
                .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
            )
            first = list(db.scalars(ordered.limit(head)))
            newest = (
                select(ChatMessage)
                .where(ChatMessage.session_id == session_id)
                .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
                .limit(tail)
            )
            last = list(reversed(list(db.scalars(newest))))
        return [*first, *last], total

    def user_message_contents(self, session_id: str, limit: int = 400) -> list[str]:
        """Oldest-first contents of the most recent ``limit`` user messages (bounded scan)."""
        with self.session_factory() as db:
            query = (
                select(ChatMessage.content)
                .where(ChatMessage.session_id == session_id, ChatMessage.role == "user")
                .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
                .limit(limit)
            )
            return list(reversed(list(db.scalars(query))))

    def all_messages(self, session_id: str) -> list[ChatMessage]:
        with self.session_factory() as db:
            query = (
                select(ChatMessage)
                .where(ChatMessage.session_id == session_id)
                .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
            )
            return list(db.scalars(query))

    def get_session_context(self, session_id: str) -> SessionContext | None:
        with self.session_factory() as db:
            session = db.get(ChatSession, session_id)
            if session is None:
                return None
            context = db.get(SessionContext, session_id)
            if context is None:
                context = SessionContext(session_id=session_id)
                db.add(context)
                db.commit()
                db.refresh(context)
            return context

    def save_session_context(self, session_id: str, **fields) -> SessionContext | None:
        with self.session_factory() as db:
            session = db.get(ChatSession, session_id)
            if session is None:
                return None
            context = db.get(SessionContext, session_id)
            if context is None:
                context = SessionContext(session_id=session_id)
                db.add(context)
            for key, value in fields.items():
                setattr(context, key, value)
            context.updated_at = utcnow()
            db.commit()
            db.refresh(context)
            return context

    def replace_session_context(
        self, session_id: str, *, context: dict[str, object], events: list[dict[str, object]]
    ) -> None:
        """Replace derived context and its change history together, or change nothing."""
        with self.session_factory() as db:
            if db.get(ChatSession, session_id) is None:
                raise SessionNotFound("This conversation was deleted.")
            row = db.get(SessionContext, session_id)
            if row is None:
                row = SessionContext(session_id=session_id)
                db.add(row)
            for key, value in context.items():
                setattr(row, key, value)
            row.updated_at = utcnow()
            db.execute(delete(MemoryEvent).where(MemoryEvent.session_id == session_id))
            db.add_all(MemoryEvent(session_id=session_id, **event) for event in events)
            db.commit()

    def add_context_run(
        self,
        session_id: str,
        *,
        current_message_id: int | None,
        response_message_id: int | None,
        expert: str,
        model: str,
        router_model: str | None,
        summary_included: bool,
        memory_ids: Sequence[str],
        recent_message_ids: Sequence[int],
        approx_context_size: int,
        context_analysis: dict[str, object],
        max_per_session: int = 64,
    ) -> ContextRun | None:
        with self.session_factory() as db:
            if db.get(ChatSession, session_id) is None:
                return None
            run = ContextRun(
                session_id=session_id,
                current_message_id=current_message_id,
                response_message_id=response_message_id,
                expert=expert,
                model=model,
                router_model=router_model,
                summary_included=summary_included,
                memory_ids_json=json.dumps(list(memory_ids)),
                recent_message_ids_json=json.dumps(list(recent_message_ids)),
                approx_context_size=max(0, approx_context_size),
                context_analysis_json=json.dumps(context_analysis),
            )
            db.add(run)
            db.flush()
            stale_ids = list(
                db.scalars(
                    select(ContextRun.id)
                    .where(ContextRun.session_id == session_id)
                    .order_by(ContextRun.created_at.desc(), ContextRun.id.desc())
                    .offset(max_per_session)
                )
            )
            if stale_ids:
                db.execute(delete(ContextRun).where(ContextRun.id.in_(stale_ids)))
            db.commit()
            db.refresh(run)
            return run

    def list_context_runs(self, session_id: str, limit: int = 64) -> list[ContextRun]:
        with self.session_factory() as db:
            query = (
                select(ContextRun)
                .where(ContextRun.session_id == session_id)
                .order_by(ContextRun.created_at.desc(), ContextRun.id.desc())
                .limit(limit)
            )
            return list(reversed(list(db.scalars(query))))

    def add_memory_event(
        self,
        session_id: str,
        *,
        memory_id: str,
        category: str,
        event_type: str,
        old_value: str | None,
        new_value: str | None,
        source_message_id: int | None,
    ) -> MemoryEvent | None:
        with self.session_factory() as db:
            if db.get(ChatSession, session_id) is None:
                return None
            event = MemoryEvent(
                session_id=session_id,
                memory_id=memory_id,
                category=category,
                event_type=event_type,
                old_value=old_value,
                new_value=new_value,
                source_message_id=source_message_id,
            )
            db.add(event)
            db.commit()
            db.refresh(event)
            return event

    def get_application_setting(self, key: str) -> str | None:
        with self.session_factory() as db:
            item = db.get(ApplicationSetting, key)
            return item.value_json if item is not None else None

    def save_application_setting(self, key: str, value_json: str) -> None:
        with self.session_factory() as db:
            item = db.get(ApplicationSetting, key)
            if item is None:
                item = ApplicationSetting(key=key, value_json=value_json)
                db.add(item)
            else:
                item.value_json = value_json
                item.updated_at = utcnow()
            db.commit()

    def create_maintenance_run(
        self,
        session_id: str,
        *,
        user_message_id: int | None,
        response_message_id: int | None,
    ) -> MaintenanceRun | None:
        with self.session_factory() as db:
            if db.get(ChatSession, session_id) is None:
                return None
            run = MaintenanceRun(
                session_id=session_id,
                user_message_id=user_message_id,
                response_message_id=response_message_id,
                status="queued",
            )
            db.add(run)
            db.commit()
            db.refresh(run)
            return run

    def update_maintenance_run(self, run_id: int, **fields) -> MaintenanceRun | None:
        with self.session_factory() as db:
            run = db.get(MaintenanceRun, run_id)
            if run is None:
                return None
            for key, value in fields.items():
                setattr(run, key, value)
            db.commit()
            db.refresh(run)
            return run

    def list_maintenance_runs(self, session_id: str, limit: int = 64) -> list[MaintenanceRun]:
        with self.session_factory() as db:
            query = (
                select(MaintenanceRun)
                .where(MaintenanceRun.session_id == session_id)
                .order_by(MaintenanceRun.queued_at.desc(), MaintenanceRun.id.desc())
                .limit(limit)
            )
            return list(reversed(list(db.scalars(query))))

    def list_memory_events(self, session_id: str, limit: int = 128) -> list[MemoryEvent]:
        with self.session_factory() as db:
            query = (
                select(MemoryEvent)
                .where(MemoryEvent.session_id == session_id)
                .order_by(MemoryEvent.created_at.desc(), MemoryEvent.id.desc())
                .limit(limit)
            )
            return list(reversed(list(db.scalars(query))))
