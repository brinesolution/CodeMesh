import asyncio

import pytest

from app.api.streaming import with_heartbeat
from app.config import Settings
from app.core.errors import OllamaUnavailable
from app.core.orchestrator import Orchestrator
from app.models.gateway import GenerationResult, RuntimeHealth, StreamChunk
from app.models.registry import build_model_registry
from app.persistence.repository import ChatRepository
from app.routing.service import RouterService

ROUTE = '{"expert":"conversation","confidence":1,"reason":"chat"}'


class HoldingGateway:
    """Streams ``first_token`` then waits on ``release`` (or raises) so tests control timing."""

    def __init__(self, first_token: str | None = "Partial", fail_after_token: bool = False):
        self.first_token = first_token
        self.fail_after_token = fail_after_token
        self.release = asyncio.Event()
        self.entered = asyncio.Event()
        self.calls = 0

    async def generate(self, *, model, messages, structured=False):
        return GenerationResult(ROUTE, model)

    async def stream(self, *, model, messages, options=None):
        self.calls += 1
        self.entered.set()
        if self.first_token:
            yield StreamChunk(text=self.first_token)
        if self.fail_after_token:
            raise OllamaUnavailable("Local Ollama is not reachable.")
        await self.release.wait()
        yield StreamChunk(text=" and the rest.")
        yield StreamChunk(done=True)

    async def health(self):
        return RuntimeHealth(True)

    async def list_models(self):
        return []

    async def unload(self, model):
        return None


def _build(tmp_path, gateway, **overrides):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'rt.db'}", **overrides)
    models = build_model_registry(settings)
    repository = ChatRepository(settings)
    router = RouterService(gateway, models, settings)
    orchestrator = Orchestrator(
        settings=settings, gateway=gateway, repository=repository, models=models, router=router
    )
    return orchestrator, repository


async def _drain(orchestrator, **kwargs):
    return [event async for event in orchestrator.stream_chat(**kwargs)]


async def test_second_request_for_a_busy_session_is_rejected_not_interleaved(tmp_path) -> None:
    gateway = HoldingGateway()
    orchestrator, repository = _build(tmp_path, gateway, session_busy_wait_seconds=0.1)
    session_id = repository.create_session().id
    first = asyncio.create_task(
        _drain(orchestrator, message="First question", mode="conversation", session_id=session_id)
    )
    await asyncio.wait_for(gateway.entered.wait(), timeout=5)

    second = await _drain(
        orchestrator, message="Second question", mode="conversation", session_id=session_id
    )

    assert [event["type"] for event in second] == ["error"]
    assert second[0]["data"]["code"] == "SESSION_BUSY"
    # The rejected request wrote nothing: no orphan user message from the second send.
    assert [m.content for m in repository.get_session(session_id).messages] == ["First question"]
    gateway.release.set()
    events = await asyncio.wait_for(first, timeout=5)
    assert events[-1]["type"] == "done"
    await orchestrator.shutdown()


async def test_a_different_session_is_not_blocked(tmp_path) -> None:
    gateway = HoldingGateway()
    orchestrator, repository = _build(tmp_path, gateway, session_busy_wait_seconds=0.1)
    busy = repository.create_session().id
    other = repository.create_session().id
    first = asyncio.create_task(
        _drain(orchestrator, message="One", mode="conversation", session_id=busy)
    )
    await asyncio.wait_for(gateway.entered.wait(), timeout=5)
    gateway.release.set()

    events = await asyncio.wait_for(
        _drain(orchestrator, message="Two", mode="conversation", session_id=other), timeout=5
    )

    assert events[-1]["type"] == "done"
    await first
    await orchestrator.shutdown()


async def test_resend_right_after_stop_waits_for_the_old_stream_to_wind_down(tmp_path) -> None:
    gateway = HoldingGateway()
    orchestrator, repository = _build(tmp_path, gateway)  # default 3 s grace
    session_id = repository.create_session().id
    first = asyncio.create_task(
        _drain(orchestrator, message="Question", mode="conversation", session_id=session_id)
    )
    await asyncio.wait_for(gateway.entered.wait(), timeout=5)
    gateway.release.set()  # the replacement stream will complete normally

    first.cancel()  # Stop ...
    second = await asyncio.wait_for(  # ... immediately followed by Resend
        _drain(orchestrator, message="Question", mode="conversation", session_id=session_id),
        timeout=5,
    )

    assert second[-1]["type"] == "done"
    assert not any(e["type"] == "error" for e in second)
    with pytest.raises(asyncio.CancelledError):
        await first
    await orchestrator.shutdown()


async def test_claim_is_released_after_completion_and_after_errors(tmp_path) -> None:
    gateway = HoldingGateway(first_token="x", fail_after_token=True)
    orchestrator, repository = _build(tmp_path, gateway)
    session_id = repository.create_session().id

    first = await _drain(orchestrator, message="a", mode="conversation", session_id=session_id)
    second = await _drain(orchestrator, message="b", mode="conversation", session_id=session_id)

    assert first[-1]["data"]["code"] == "OLLAMA_UNAVAILABLE"
    assert second[-1]["data"]["code"] == "OLLAMA_UNAVAILABLE"  # not SESSION_BUSY
    assert orchestrator._active_streams == set()  # noqa: SLF001
    await orchestrator.shutdown()


async def test_stopping_mid_answer_keeps_the_partial_answer(tmp_path) -> None:
    gateway = HoldingGateway(first_token="Half an answer")
    orchestrator, repository = _build(tmp_path, gateway)
    session_id = repository.create_session().id
    task = asyncio.create_task(
        _drain(orchestrator, message="Explain", mode="conversation", session_id=session_id)
    )
    await asyncio.wait_for(gateway.entered.wait(), timeout=5)
    await asyncio.sleep(0.05)  # let the first token be consumed
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    messages = repository.get_session(session_id).messages
    assert [m.role for m in messages] == ["user", "assistant"]
    assert messages[1].content == "Half an answer"
    assert messages[1].validation_status == "interrupted"
    assert messages[1].route == "conversation"
    await orchestrator.shutdown()


async def test_a_failure_after_some_tokens_keeps_the_partial_answer_and_reports_the_error(
    tmp_path,
) -> None:
    gateway = HoldingGateway(first_token="Started well", fail_after_token=True)
    orchestrator, repository = _build(tmp_path, gateway)
    session_id = repository.create_session().id

    events = await _drain(
        orchestrator, message="Explain", mode="conversation", session_id=session_id
    )

    assert events[-1]["type"] == "error"
    stored = repository.get_session(session_id).messages
    assert [m.role for m in stored] == ["user", "assistant"]
    assert stored[1].content == "Started well"
    assert stored[1].validation_status == "interrupted"
    await orchestrator.shutdown()


async def test_the_next_turn_sees_the_interrupted_answer_in_context(tmp_path) -> None:
    gateway = HoldingGateway(first_token="Half an answer", fail_after_token=True)
    orchestrator, repository = _build(tmp_path, gateway)
    session_id = repository.create_session().id
    await _drain(orchestrator, message="Explain", mode="conversation", session_id=session_id)

    current = repository.add_message(session_id, role="user", content="Continue please")
    from app.context.schemas import ContextAnalysis

    package = orchestrator.context.build_specialist_context(
        session_id, 5000, "Continue please", ContextAnalysis(), current_message_id=current.id
    )

    assert [m["content"] for m in package.recent_messages] == ["Explain", "Half an answer"]
    await orchestrator.shutdown()


# ---- heartbeat ---------------------------------------------------------------------------------


async def _slow_source(delays):
    for index, delay in enumerate(delays):
        await asyncio.sleep(delay)
        yield {"type": "token", "data": {"text": str(index)}}


async def test_heartbeat_fills_quiet_gaps_without_reordering_events() -> None:
    events = [e async for e in with_heartbeat(_slow_source([0.18, 0.02]), 0.05)]

    types = [e["type"] for e in events]
    assert types.count("heartbeat") >= 2
    assert [e["data"]["text"] for e in events if e["type"] == "token"] == ["0", "1"]
    assert types[-1] == "token"  # no trailing heartbeat after the source finished


async def test_fast_streams_get_no_heartbeats() -> None:
    events = [e async for e in with_heartbeat(_slow_source([0, 0, 0]), 5)]
    assert [e["type"] for e in events] == ["token", "token", "token"]


async def test_heartbeat_propagates_source_errors() -> None:
    async def failing():
        yield {"type": "token", "data": {"text": "a"}}
        raise RuntimeError("boom")

    seen = []
    with pytest.raises(RuntimeError, match="boom"):
        async for event in with_heartbeat(failing(), 5):
            seen.append(event)
    assert [e["type"] for e in seen] == ["token"]


async def test_closing_the_heartbeat_stream_closes_the_source() -> None:
    closed = asyncio.Event()

    async def source():
        try:
            while True:
                await asyncio.sleep(0.01)
                yield {"type": "token", "data": {"text": "x"}}
        finally:
            closed.set()

    stream = with_heartbeat(source(), 5)
    await stream.__anext__()
    await stream.aclose()

    assert closed.is_set()


async def test_failure_after_the_final_answer_is_saved_does_not_duplicate_it(tmp_path) -> None:
    class LateFailureGateway(HoldingGateway):
        async def health(self):  # called after the answer is stored, while closing the stream
            raise RuntimeError("telemetry exploded")

    gateway = LateFailureGateway(first_token="Complete answer.")
    gateway.release.set()
    orchestrator, repository = _build(tmp_path, gateway)
    session_id = repository.create_session().id

    events = await _drain(
        orchestrator, message="Explain", mode="conversation", session_id=session_id
    )

    assert events[-1]["type"] == "error"
    assistants = [m for m in repository.get_session(session_id).messages if m.role == "assistant"]
    assert len(assistants) == 1
    assert assistants[0].validation_status != "interrupted"
    await orchestrator.shutdown()
