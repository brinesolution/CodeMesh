import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterator
from datetime import UTC, datetime
from typing import Any

from app.config import Settings
from app.context.extraction import historical_project_changes
from app.context.intelligence import ContextIntelligence
from app.context.notes import candidate_sentences
from app.context.schemas import (
    ContextAnalysis,
    ContextIntelligenceSettings,
    SessionContextState,
    SpecialistContext,
)
from app.context.service import ContextMemoryService, MemoryEventData
from app.context.settings import ContextSettingsService
from app.context.tokens import estimate_messages, estimate_tokens
from app.core.context_manager import ContextManager
from app.core.errors import (
    CodeMeshError,
    ContextRebuildFailed,
    EmptyModelResponse,
    SessionBusy,
    SessionNotFound,
)
from app.experts.base import ExpertDefinition
from app.experts.registry import get_expert
from app.models.gateway import GenerationOptions, ModelGateway
from app.models.lifecycle import ModelLifecycle
from app.models.registry import ModelRegistry
from app.models.think_filter import ThinkFilter
from app.persistence.repository import ChatRepository
from app.persistence.tables import ChatMessage
from app.routing.schema import ExpertRoute, RouteResult
from app.routing.service import RouterService
from app.telemetry.system import system_snapshot
from app.telemetry.timing import Stopwatch
from app.validation.base import ValidationResult
from app.validation.code import validate_python_response
from app.validation.stem import validate_stem_response

logger = logging.getLogger(__name__)

INSTRUCTION_TOKENS = 200  # room for the specialist instructions next to the message


class Orchestrator:
    def __init__(
        self,
        *,
        settings: Settings,
        gateway: ModelGateway,
        repository: ChatRepository,
        models: ModelRegistry,
        router: RouterService,
        context_intelligence: ContextIntelligence | None = None,
        context_settings: ContextSettingsService | None = None,
    ) -> None:
        self.settings = settings
        self.gateway = gateway
        self.repository = repository
        self.models = models
        self.router = router
        self.context_memory = ContextMemoryService(repository, settings)
        self.context_settings = context_settings or ContextSettingsService(repository)
        self.context_intelligence = context_intelligence or ContextIntelligence(
            gateway, models, settings
        )
        # The router stays resident; never unload it as a "previous specialist" even when the
        # user assigns the same model to the router and a specialist.
        self.lifecycle = ModelLifecycle(
            gateway,
            protected_models=lambda: {self.models.get_model("router").model},
            unload_previous=settings.unload_previous_specialist,
            min_free_ram_percent=settings.min_free_ram_percent,
        )
        self.context = ContextManager(
            repository,
            settings.context_turns,
            settings=settings,
            memory_service=self.context_memory,
        )
        self._active_streams: set[str] = set()
        self._rebuilding: set[str] = set()
        self._maintenance_tasks: dict[str, asyncio.Task[dict[str, object]]] = {}
        self._maintenance_locks: dict[str, asyncio.Lock] = {}
        self._memory_release: asyncio.Task[None] | None = None

    def ensure_session(self, session_id: str | None, mode: str) -> str:
        if session_id and self.repository.get_session(session_id, include_messages=False):
            return session_id
        return self.repository.create_session(preferred_mode=mode).id

    async def shutdown(self) -> None:
        tasks: list[asyncio.Task[Any]] = list(self._maintenance_tasks.values())
        if self._memory_release is not None:
            tasks.append(self._memory_release)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._maintenance_tasks.clear()
        self._maintenance_locks.clear()

    async def rebuild_context(self, session_id: str) -> dict[str, object]:
        """Rebuild derived context from durable raw messages without rewriting them.

        Everything is derived in memory and saved once at the end, so a rebuild that fails or is
        cancelled leaves the existing memory and summary exactly as they were.
        """
        if self.repository.get_session(session_id, include_messages=False) is None:
            raise SessionNotFound("Session not found")
        context_settings = self.context_settings.effective(self.context_settings.get())
        if not context_settings.shared_context_enabled:
            return self.context_memory.context_view(session_id) or {}
        if not await self._claim_session(session_id):
            raise SessionBusy("This conversation is still answering. Try again when it is done.")
        self._rebuilding.add(session_id)
        try:
            await self._cancel_maintenance(session_id)
            state, events = await self._rederive_context(session_id, context_settings)
            self.context_memory.replace(session_id, state, events)
        finally:
            self._rebuilding.discard(session_id)
            self._active_streams.discard(session_id)
        return self.context_memory.context_view(session_id) or {}

    def is_rebuilding(self, session_id: str) -> bool:
        """True while a rebuild is about to replace this session's memory."""
        return session_id in self._rebuilding

    async def _cancel_maintenance(self, session_id: str) -> None:
        task = self._maintenance_tasks.get(session_id)
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _rederive_context(
        self, session_id: str, context_settings: ContextIntelligenceSettings
    ) -> tuple[SessionContextState, list[MemoryEventData]]:
        state = SessionContextState()
        events: list[MemoryEventData] = []
        memory_calls = memory_failures = 0
        messages = self.repository.all_messages(session_id)
        for index, message in enumerate(messages):
            if message.role != "user":
                continue
            analysis = self.context_intelligence.analyze(
                message.content,
                state,
                reference_resolution_enabled=context_settings.reference_resolution_enabled,
            )
            state = self.context_memory.with_analysis(state, analysis, None)
            if index + 1 >= len(messages) or messages[index + 1].role != "assistant":
                continue
            if (
                not context_settings.structured_memory_enabled
                or ContextMemoryService.is_trivial(message.content)
            ):
                continue
            update, _, memory_model, failed = await self.context_intelligence.update_memory(
                message.content
            )
            if candidate_sentences(message.content):
                memory_calls += 1
                memory_failures += failed
            state, changed = self.context_memory.with_memory_update(
                state,
                update,
                source_message_id=message.id,
                router_model=memory_model,
                source_text=message.content,
            )
            events.extend(changed)
        if memory_failures:
            raise ContextRebuildFailed(
                "The local router model did not respond, so nothing was changed."
            )

        state = await self._with_detected_topic(
            state, [item.content for item in messages if item.role == "user"], context_settings
        )
        history = historical_project_changes(self.repository.user_message_contents(session_id))
        while context_settings.rolling_summary_enabled:
            batch = self.context_memory.summary_batch(session_id, state)
            if batch is None:
                break
            summary_update, _, summary_model, failed = (
                await self.context_intelligence.update_summary(
                    state, batch.lines, batch.through_message_id
                )
            )
            if failed:
                raise ContextRebuildFailed(
                    "The local router model could not summarize this conversation, so nothing "
                    "was changed."
                )
            state = self.context_memory.with_summary_update(
                state,
                summary_update,
                through_message_id=batch.through_message_id,
                router_model=summary_model,
                history=history,
            )
        return state, events

    async def _with_detected_topic(
        self,
        state: SessionContextState,
        user_messages: list[str],
        context_settings: ContextIntelligenceSettings,
    ) -> SessionContextState:
        """``state`` with the topic of the newest message that names one."""
        if not context_settings.smart_context_analysis_enabled:
            return state
        for content in reversed(user_messages[-3:]):
            topic = await self.context_intelligence.detect_topic(content)
            if topic:
                return self.context_memory.with_analysis(
                    state, ContextAnalysis(topic=topic), self.models.get_model("router").model
                )
        return state

    async def stream_chat(
        self, *, message: str, mode: str, session_id: str | None, regenerate: bool = False
    ) -> AsyncIterator[dict[str, object]]:
        """Run one chat turn, guaranteeing a session never has two answers in flight.

        ``regenerate`` answers the conversation's newest prompt again instead of storing the same
        prompt twice; the old answer is replaced once the new one is complete.
        """
        claimed: list[str] = []
        turn = self._run_chat(
            message=message,
            mode=mode,
            session_id=session_id,
            regenerate=regenerate,
            claimed=claimed,
        )
        try:
            async for event in turn:
                yield event
        finally:
            # Closing explicitly saves a partial answer before the session is free again.
            await turn.aclose()
            for claimed_id in claimed:
                self._active_streams.discard(claimed_id)
            self._queue_memory_release()

    def _queue_memory_release(self) -> None:
        """After the turn and its maintenance, unload idle models if RAM is running short."""
        if self.settings.min_free_ram_percent <= 0:
            return
        if self._memory_release is not None and not self._memory_release.done():
            return

        async def worker() -> None:
            while self._maintenance_tasks:  # these calls still need the router model
                await asyncio.wait(list(self._maintenance_tasks.values()))
            await self.lifecycle.release_memory(busy=lambda: bool(self._active_streams))

        self._memory_release = asyncio.create_task(worker(), name="codemesh-memory-release")

    async def _claim_session(self, session_id: str) -> bool:
        """Claim the session for one in-flight answer; wait briefly for a winding-down one."""
        deadline = asyncio.get_running_loop().time() + self.settings.session_busy_wait_seconds
        while session_id in self._active_streams:
            if asyncio.get_running_loop().time() >= deadline:
                return False
            await asyncio.sleep(0.05)
        self._active_streams.add(session_id)
        return True

    def _save_interrupted_answer(
        self,
        session_id: str,
        parts: list[str],
        route: RouteResult | None,
        model: str | None,
        replaced_ids: list[int],
    ) -> None:
        """Keep what the user already saw when generation is stopped or fails mid-stream, so the
        stored conversation (and the next turn's context) matches the screen."""
        text = "".join(parts).strip()
        if not text or route is None:
            return
        if replaced_ids:
            return  # a regeneration that did not finish leaves the previous answer in place
        try:
            self.repository.add_message(
                session_id,
                role="assistant",
                content=text,
                route=route.expert.value,
                model=model,
                route_confidence=route.confidence,
                route_latency_ms=route.latency_ms,
                validation_status="interrupted",
            )
        except Exception:
            logger.warning("interrupted_answer_not_saved session_id=%s", session_id, exc_info=True)

    def _begin_turn(
        self, session_id: str, message: str, regenerate: bool
    ) -> tuple[ChatMessage, list[int]]:
        """The stored prompt for this turn plus the ids of any old answers it will replace."""
        if regenerate:
            stored, answers = self.repository.last_turn(session_id)
            # Reuse the stored prompt only when it really is the one being asked about. If the
            # first attempt failed before it was saved, this is simply a new prompt.
            if stored is not None and stored.content.strip() == message.strip():
                return stored, [answer.id for answer in answers]
        return self.repository.add_message(session_id, role="user", content=message), []

    async def _run_chat(
        self,
        *,
        message: str,
        mode: str,
        session_id: str | None,
        regenerate: bool,
        claimed: list[str],
    ) -> AsyncGenerator[dict[str, object], None]:
        if not message.strip():
            yield {
                "type": "error",
                "data": {"code": "EMPTY_MESSAGE", "message": "Message cannot be empty."},
            }
            return
        too_long = self._input_too_long(message)
        if too_long is not None:
            yield {"type": "error", "data": {"code": "INPUT_TOO_LONG", "message": too_long}}
            return

        session_id = self.ensure_session(session_id, mode)
        if not await self._claim_session(session_id):
            yield {
                "type": "error",
                "data": {
                    "code": "SESSION_BUSY",
                    "message": "This conversation is still answering. Wait for it or press Stop.",
                },
            }
            return
        claimed.append(session_id)
        stored_context_settings = self.context_settings.get()
        effective_context_settings = self.context_settings.effective(stored_context_settings)
        await self._wait_for_prior_maintenance(session_id)
        user_message, replaced_ids = self._begin_turn(session_id, message, regenerate)
        total_timer = Stopwatch()
        parts: list[str] = []
        streaming_route: RouteResult | None = None
        streaming_model: str | None = None
        try:
            if mode != "auto":
                route = self.router.manual(mode)
            else:
                recent_for_router, previous_expert = self._router_context(
                    session_id, user_message.id, effective_context_settings
                )
                route = await self.router.route(
                    message, recent=recent_for_router, previous_expert=previous_expert
                )
            analysis_timer = Stopwatch()
            analysis = self._analyze_context(session_id, message, effective_context_settings)
            context_model = self.models.get_model("router").model
            self.context_memory.record_analysis(session_id, analysis, None)
            context_latency = analysis_timer.elapsed_ms()
            route = route.model_copy(
                update={
                    "topic": analysis.topic,
                    "context_router_model": context_model,
                    "context_latency_ms": context_latency,
                    "requires_history": analysis.requires_history,
                    "requires_summary": analysis.requires_summary,
                    "reference_detected": analysis.reference_detected,
                    "recent_turns_needed": analysis.recent_turns_needed,
                }
            )
            expert = get_expert(route.expert.value)
            expert_model = self.models.get_model(expert.model_key)
            yield {
                "type": "route",
                "data": {
                    "session_id": session_id,
                    **route.model_dump(mode="json"),
                    "expert_name": expert.display_name,
                    "expert_model": expert_model.model,
                    "expert_model_label": expert_model.label,
                },
            }
            yield {
                "type": "status",
                "data": {"state": "model_loading", "model": expert_model.model},
            }
            await self.lifecycle.prepare_specialist(expert_model.model)
            context_package, prompt_messages = self._build_prompt(
                session_id,
                expert,
                message,
                analysis,
                context_settings=effective_context_settings,
                current_message_id=user_message.id,
            )
            context_state_snapshot = self.context_memory.get(session_id)
            context_metadata = {
                "session_id": session_id,
                "mode": route.mode,
                "expert": route.expert.value,
                "router_model": context_model,
                "specialist_model": expert_model.model,
                "recent_message_count": len(context_package.recent_messages),
                "recalled_message_count": len(context_package.recalled_messages),
                "recent_message_roles": [
                    item["role"] for item in context_package.recent_messages
                ],
                "summary_included": bool(context_package.summary),
                "structured_memory_included": bool(context_package.relevant_memory),
                "memory_item_count": len(context_package.relevant_memory),
                "current_goal_included": bool(context_package.current_goal),
                "historical_changes_included": bool(context_package.historical_changes),
                "context_analysis": {
                    "topic": analysis.topic,
                    "requires_history": analysis.requires_history,
                    "requires_summary": analysis.requires_summary,
                    "reference_detected": analysis.reference_detected,
                    "recent_turns_needed": analysis.recent_turns_needed,
                },
                "route_confidence": route.confidence,
                "context_analysis_latency_ms": context_latency,
            }
            generation_timer = Stopwatch()
            streaming_route, streaming_model = route, expert_model.model
            think = ThinkFilter()
            thinking_shown = truncated = False
            load_duration_ns: int | None = None
            async for chunk in self.gateway.stream(
                model=expert_model.model,
                messages=prompt_messages,
                options=self._generation_options(expert.temperature, prompt_messages),
            ):
                if chunk.thinking and not thinking_shown and not parts:
                    thinking_shown = True
                    yield {"type": "status", "data": {"state": "thinking"}}
                visible = think.feed(chunk.text) if chunk.text else ""
                if visible:
                    if not parts:
                        # Only now: until the first word the model may still be loading.
                        yield {"type": "status", "data": {"state": "generating"}}
                    parts.append(visible)
                    yield {"type": "token", "data": {"text": visible}}
                if chunk.done:
                    truncated = chunk.done_reason == "length"
                    load_duration_ns = chunk.load_duration_ns
                    break
            trailing = think.flush()
            if trailing:
                parts.append(trailing)
                yield {"type": "token", "data": {"text": trailing}}
            answer = "".join(parts).strip()
            if not answer:
                raise EmptyModelResponse(
                    "The model used its whole reply on hidden reasoning. Try a shorter question."
                    if truncated
                    else "The model returned an empty response. Try again or choose another "
                    "specialist."
                )
            # An incomplete answer cannot be judged (half a code block never parses), and a repair
            # would be cut off at the same place. It is stored and shown as what it is.
            validation = (
                ValidationResult(
                    "length", "truncated", "The answer stopped at the length limit."
                )
                if truncated
                else self._validate(route, message, answer)
            )
            if validation.status == "invalid" and self.settings.auto_repair_enabled:
                yield {"type": "status", "data": {"state": "repairing"}}
                repaired = await self._repair_answer(
                    expert_model.model, expert.temperature, prompt_messages, answer, validation
                )
                if repaired:
                    revalidated = self._validate(route, message, repaired)
                    # Only a rewrite that demonstrably passes the same check may replace what the
                    # user already read; "nothing to check" is not a pass.
                    if revalidated.status == "valid":
                        answer = repaired
                        validation = ValidationResult(
                            revalidated.kind,
                            revalidated.status,
                            f"{revalidated.detail} (fixed automatically after a failed check)",
                        )
                        yield {"type": "replace", "data": {"text": answer}}
            generation_latency = generation_timer.elapsed_ms()
            assistant_message = self.repository.add_message(
                session_id,
                role="assistant",
                content=answer,
                route=route.expert.value,
                model=expert_model.model,
                route_confidence=route.confidence,
                route_latency_ms=route.latency_ms,
                generation_latency_ms=generation_latency,
                validation_status=validation.status,
                replaces=replaced_ids,
            )
            # The final answer is now stored: a later failure or disconnect (for example while
            # the closing events are sent) must not save the same text again as "interrupted".
            parts.clear()
            maintenance_run = self.repository.create_maintenance_run(
                session_id,
                user_message_id=user_message.id,
                response_message_id=assistant_message.id,
            )
            maintenance = self._queue_context_maintenance(
                session_id=session_id,
                user_message=message,
                source_message_id=user_message.id,
                response_message_id=assistant_message.id,
                context_settings=effective_context_settings,
                maintenance_run_id=maintenance_run.id if maintenance_run else None,
            )
            context_run = self.repository.add_context_run(
                session_id,
                current_message_id=user_message.id,
                response_message_id=assistant_message.id,
                expert=route.expert.value,
                model=expert_model.model,
                router_model=context_model,
                summary_included=bool(context_package.summary),
                memory_ids=[item.id for item in context_package.relevant_memory],
                recent_message_ids=context_package.recent_message_ids,
                approx_context_size=sum(len(item["content"]) for item in prompt_messages),
                context_analysis={
                    **context_metadata,
                    "current_goal_included": bool(context_package.current_goal),
                    "historical_changes_included": bool(context_package.historical_changes),
                    "maintenance_run_id": maintenance["maintenance_run_id"],
                    "maintenance_status": maintenance["maintenance_status"],
                    "summary_text_snapshot": context_package.summary,
                    "summary_through_message_id_snapshot": (
                        context_state_snapshot.summary_through_message_id
                    ),
                    "memory_items_snapshot": [
                        item.model_dump(mode="json")
                        for item in context_package.relevant_memory
                    ],
                    "current_goal_snapshot": context_package.current_goal,
                },
            )
            yield {"type": "validation", "data": validation.__dict__}
            health = await self.gateway.health()
            metrics = {
                "route_latency_ms": route.latency_ms,
                "model_switch_latency_ms": round((load_duration_ns or 0) / 1_000_000, 2),
                "generation_latency_ms": generation_latency,
                "specialist_generation_latency_ms": generation_latency,
                "routing_context_latency_ms": (route.latency_ms or 0)
                + (route.context_latency_ms or 0),
                "memory_update_latency_ms": maintenance["memory_update_latency_ms"],
                "summary_update_latency_ms": maintenance["summary_update_latency_ms"],
                "total_latency_ms": total_timer.elapsed_ms(),
                "model": expert_model.model,
                "context": {
                    **context_metadata,
                    "context_run_id": context_run.id if context_run else None,
                    "memory_update_status": maintenance["memory_update_status"],
                    "summary_update_status": maintenance["summary_update_status"],
                    "memory_model": maintenance["memory_model"],
                    "summary_model": maintenance["summary_model"],
                    "maintenance_run_id": maintenance["maintenance_run_id"],
                },
                "telemetry": system_snapshot(expert_model.model, health.reachable),
            }
            yield {"type": "metrics", "data": metrics}
            yield {
                "type": "done",
                "data": {
                    "session_id": session_id,
                    "message": answer,
                    "route": route.model_dump(mode="json"),
                    "model": expert_model.model,
                    "validation": validation.__dict__,
                    "metrics": metrics,
                },
            }
        except (asyncio.CancelledError, GeneratorExit):
            # Preserve asyncio cancellation semantics (client disconnect / Stop) instead of
            # converting it into an application error that would be swallowed as a failure.
            # GeneratorExit is the same event arriving while a token is being handed over.
            logger.info("generation_cancelled session_id=%s", session_id)
            self._save_interrupted_answer(
                session_id, parts, streaming_route, streaming_model, replaced_ids
            )
            raise
        except CodeMeshError as exc:
            logger.warning("request_failed code=%s", exc.code)
            self._save_interrupted_answer(
                session_id, parts, streaming_route, streaming_model, replaced_ids
            )
            yield {"type": "error", "data": {"code": exc.code, "message": str(exc)}}
        except Exception:
            logger.exception("request_failed code=INTERNAL_ERROR")
            self._save_interrupted_answer(
                session_id, parts, streaming_route, streaming_model, replaced_ids
            )
            yield {
                "type": "error",
                "data": {
                    "code": "INTERNAL_ERROR",
                    "message": "The local request could not be completed.",
                },
            }

    def _analyze_context(
        self, session_id: str, message: str, context_settings: ContextIntelligenceSettings
    ) -> ContextAnalysis:
        if not context_settings.shared_context_enabled:
            return ContextAnalysis()
        return self.context_intelligence.analyze(
            message,
            self.context_memory.get(session_id),
            reference_resolution_enabled=context_settings.reference_resolution_enabled,
        )

    async def _wait_for_prior_maintenance(self, session_id: str) -> None:
        task = self._maintenance_tasks.get(session_id)
        if task is None or task.done():
            return
        try:
            await asyncio.wait_for(
                asyncio.shield(task), timeout=self.settings.maintenance_wait_seconds
            )
        except TimeoutError:
            logger.info("context_maintenance_wait_timeout session_id=%s", session_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug(
                "prior_context_maintenance_failed session_id=%s", session_id, exc_info=True
            )

    def _queue_context_maintenance(
        self,
        *,
        session_id: str,
        user_message: str,
        source_message_id: int,
        response_message_id: int,
        context_settings: ContextIntelligenceSettings,
        maintenance_run_id: int | None,
    ) -> dict[str, object]:
        previous = self._maintenance_tasks.get(session_id)
        lock = self._maintenance_locks.setdefault(session_id, asyncio.Lock())

        async def worker() -> dict[str, object]:
            if previous is not None:
                try:
                    await previous
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.debug(
                        "previous_context_maintenance_failed session_id=%s",
                        session_id,
                        exc_info=True,
                    )
            async with lock:
                started_at = datetime.now(UTC).replace(tzinfo=None)
                if maintenance_run_id is not None:
                    self.repository.update_maintenance_run(
                        maintenance_run_id,
                        started_at=started_at,
                        status="running",
                    )
                started = asyncio.get_running_loop().time()
                try:
                    result = await self._maintain_context(
                        session_id,
                        user_message,
                        source_message_id,
                        context_settings=context_settings,
                    )
                    status = "completed"
                    error = None
                except asyncio.CancelledError:
                    if maintenance_run_id is not None:
                        self.repository.update_maintenance_run(
                            maintenance_run_id,
                            completed_at=datetime.now(UTC).replace(tzinfo=None),
                            status="cancelled",
                        )
                    raise
                except Exception as exc:  # keep a maintenance failure off the chat path
                    logger.exception("context_maintenance_failed session_id=%s", session_id)
                    result = {
                        "memory_update_latency_ms": 0.0,
                        "summary_update_latency_ms": 0.0,
                        "memory_update_status": "failed",
                        "summary_update_status": "failed",
                        "memory_model": None,
                        "summary_model": None,
                    }
                    status = "failed"
                    error = str(exc)[:500]
                latency_ms = round((asyncio.get_running_loop().time() - started) * 1000, 2)
                if maintenance_run_id is not None:
                    self.repository.update_maintenance_run(
                        maintenance_run_id,
                        completed_at=datetime.now(UTC).replace(tzinfo=None),
                        status=status,
                        latency_ms=latency_ms,
                        memory_status=result["memory_update_status"],
                        summary_status=result["summary_update_status"],
                        error=error,
                    )
                return {
                    **result,
                    "maintenance_status": status,
                    "maintenance_run_id": maintenance_run_id,
                }

        task = asyncio.create_task(worker(), name=f"codemesh-maintenance-{session_id}")
        self._maintenance_tasks[session_id] = task

        def _finished(completed: asyncio.Task[dict[str, object]]) -> None:
            if not completed.cancelled():
                try:
                    completed.exception()
                except Exception:
                    logger.debug("maintenance_task_observation_failed", exc_info=True)
            if self._maintenance_tasks.get(session_id) is completed:
                self._maintenance_tasks.pop(session_id, None)

        task.add_done_callback(_finished)
        return {
            "memory_update_latency_ms": 0.0,
            "summary_update_latency_ms": 0.0,
            "memory_update_status": "queued",
            "summary_update_status": "queued",
            "memory_model": self.models.get_model("router").model
            if context_settings.structured_memory_enabled
            else None,
            "summary_model": self.models.get_model("router").model
            if context_settings.rolling_summary_enabled
            else None,
            "maintenance_status": "queued",
            "maintenance_run_id": maintenance_run_id,
        }

    async def _maintain_context(
        self,
        session_id: str,
        user_message: str,
        source_message_id: int,
        *,
        context_settings: ContextIntelligenceSettings,
    ) -> dict[str, object]:
        memory_latency = 0.0
        summary_latency = 0.0
        memory_status = "disabled" if not context_settings.structured_memory_enabled else "skipped"
        summary_status = "disabled" if not context_settings.rolling_summary_enabled else "not_due"
        memory_model: str | None = None
        summary_model: str | None = None
        if context_settings.smart_context_analysis_enabled:
            try:
                topic = await self.context_intelligence.detect_topic(user_message)
                if topic:
                    self.context_memory.record_analysis(
                        session_id,
                        ContextAnalysis(topic=topic),
                        self.models.get_model("router").model,
                    )
            except Exception:
                logger.debug("topic_detection_failed session_id=%s", session_id, exc_info=True)
        if context_settings.structured_memory_enabled and not ContextMemoryService.is_trivial(
            user_message
        ):
            try:
                state = self.context_memory.get(session_id)
                update, memory_latency, model, fallback = (
                    await self.context_intelligence.update_memory(user_message)
                )
                memory_model = model
                saved_state = self.context_memory.apply_memory_update(
                    session_id,
                    update,
                    source_message_id=source_message_id,
                    router_model=model,
                    source_text=user_message,
                )
                if saved_state.memory != state.memory:
                    memory_status = "fallback" if fallback else "updated"
                else:
                    memory_status = "empty"
            except Exception:
                memory_status = "failed"
                logger.debug("memory_update_failed session_id=%s", session_id, exc_info=True)

        try:
            batch = (
                self.context_memory.summary_batch(session_id)
                if context_settings.rolling_summary_enabled
                else None
            )
        except Exception:
            logger.debug("summary_batch_failed session_id=%s", session_id, exc_info=True)
            batch = None
        if batch is not None:
            try:
                state = self.context_memory.get(session_id)
                summary_update, summary_latency, model, fallback = (
                    await self.context_intelligence.update_summary(
                        state, batch.lines, batch.through_message_id
                    )
                )
                summary_model = model
                if fallback:
                    # Leave the boundary where it was: these messages are retried next turn.
                    summary_status = "failed"
                else:
                    self.context_memory.apply_summary_update(
                        session_id,
                        summary_update,
                        through_message_id=batch.through_message_id,
                        router_model=model,
                    )
                    summary_status = "updated"
            except Exception:
                summary_status = "failed"
                logger.debug("summary_update_failed session_id=%s", session_id, exc_info=True)
        return {
            "memory_update_latency_ms": memory_latency,
            "summary_update_latency_ms": summary_latency,
            "memory_update_status": memory_status,
            "summary_update_status": summary_status,
            "memory_model": memory_model,
            "summary_model": summary_model,
        }

    def _router_context(
        self,
        session_id: str,
        current_message_id: int,
        context_settings: ContextIntelligenceSettings,
    ) -> tuple[list[dict[str, str]] | None, ExpertRoute | None]:
        """Recent turns and the previous specialist, so follow-ups route to the right expert."""
        if not (
            context_settings.shared_context_enabled and context_settings.recent_context_enabled
        ):
            return None, None
        rows = self.repository.recent_messages(session_id, 4, before_id=current_message_id)
        if not rows:
            return None, None
        previous: ExpertRoute | None = None
        for item in reversed(rows):
            if item.role == "assistant" and item.route:
                try:
                    previous = ExpertRoute(item.route)
                except ValueError:
                    previous = None
                break
        return [{"role": item.role, "content": item.content} for item in rows], previous

    @property
    def _prompt_tokens(self) -> int:
        """How much of the window the prompt may use; the rest is kept for the answer."""
        window = self.settings.specialist_num_ctx
        return window - min(self.settings.max_new_tokens, max(512, window // 3))

    def _input_too_long(self, message: str) -> str | None:
        limit = self.settings.max_prompt_chars
        if len(message) > limit:
            return f"This message has {len(message):,} characters; the limit is {limit:,}."
        if estimate_tokens(message) + INSTRUCTION_TOKENS > self._prompt_tokens:
            # Digits, symbols and non-Latin scripts need far more tokens per character.
            return "This message is too long for the local model to read. Please split it up."
        return None

    def _build_prompt(
        self,
        session_id: str,
        expert: ExpertDefinition,
        message: str,
        analysis: ContextAnalysis,
        *,
        context_settings: ContextIntelligenceSettings,
        current_message_id: int,
    ) -> tuple[SpecialistContext, list[dict[str, str]]]:
        """The specialist prompt, with less background when it would not fit the window."""
        limit = expert.context_char_limit
        fixed = estimate_messages(
            [{"content": expert.system_prompt}, {"content": message}]
        )
        while True:
            package = self.context.build_specialist_context(
                session_id,
                limit,
                message,
                analysis,
                context_settings=context_settings,
                current_message_id=current_message_id,
            )
            messages = package.to_messages(expert.system_prompt)
            needed = estimate_messages(messages)
            background = limit - len(message)
            if needed <= self._prompt_tokens or background <= 0:
                return package, messages
            share = max(0.0, (self._prompt_tokens - fixed) / max(1, needed - fixed))
            background = int(background * min(share, 0.9) * 0.95)
            limit = len(message) + (background if background >= 200 else 0)

    def _generation_options(
        self, temperature: float, messages: list[dict[str, str]]
    ) -> GenerationOptions:
        window = self.settings.specialist_num_ctx
        return GenerationOptions(
            temperature=temperature,
            num_ctx=window,
            # Past the window Ollama would drop the start of the prompt while it is answering.
            num_predict=max(
                256, min(self.settings.max_new_tokens, window - estimate_messages(messages))
            ),
            think=False if self.settings.specialist_thinking == "off" else None,
        )

    async def _repair_answer(
        self,
        model: str,
        temperature: float,
        prompt_messages: list[dict[str, str]],
        answer: str,
        validation: ValidationResult,
    ) -> str | None:
        """One bounded retry: show the specialist its own failed answer and the check result.

        Returns the corrected answer, or None when the retry fails or produces nothing.
        """
        fix = (
            "Put the full corrected code in a single fenced block."
            if validation.kind == "python_syntax"
            else "Recalculate every step and correct anything that depends on the mistake."
        )
        messages = [
            *prompt_messages,
            {"role": "assistant", "content": answer},
            {
                "role": "user",
                "content": (
                    f"Your previous answer failed an automatic check: {validation.detail} "
                    f"Reply with the complete corrected answer, keeping the same format. {fix}"
                ),
            },
        ]
        if estimate_messages(messages) > self._prompt_tokens:
            return None  # the failed answer does not fit next to the question any more
        think = ThinkFilter()
        parts: list[str] = []
        try:
            async for chunk in self.gateway.stream(
                model=model,
                messages=messages,
                options=self._generation_options(min(temperature, 0.1), messages),
            ):
                if chunk.text:
                    parts.append(think.feed(chunk.text))
                if chunk.done:
                    if chunk.done_reason == "length":
                        return None  # half a correction is not a correction
                    break
            parts.append(think.flush())
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.info("answer_repair_failed", exc_info=True)
            return None
        repaired = "".join(parts).strip()
        return repaired or None

    @staticmethod
    def _validate(route: RouteResult, prompt: str, answer: str):
        if route.expert.value == "coding":
            return validate_python_response(answer)
        if route.expert.value == "stem":
            return validate_stem_response(prompt, answer)
        return ValidationResult("none", "not_applicable", "No deterministic validator configured.")

    async def chat(
        self, *, message: str, mode: str, session_id: str | None, regenerate: bool = False
    ) -> dict[str, object]:
        final: dict[str, object] | None = None
        async for event in self.stream_chat(
            message=message, mode=mode, session_id=session_id, regenerate=regenerate
        ):
            if event["type"] == "done":
                final = event["data"]  # type: ignore[assignment]
            if event["type"] == "error":
                return {"error": event["data"]}
        return final or {"error": {"code": "NO_RESPONSE", "message": "No response was produced."}}
