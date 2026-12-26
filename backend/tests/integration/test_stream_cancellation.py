import asyncio

import pytest

from app.config import Settings
from app.core.orchestrator import Orchestrator
from app.models.gateway import GenerationResult, RuntimeHealth
from app.models.registry import build_model_registry
from app.persistence.repository import ChatRepository
from app.routing.service import RouterService


class BlockingGateway:
    """Fake gateway whose specialist stream never finishes (request is cancelled mid-flight)."""

    def __init__(self) -> None:
        self.generating = asyncio.Event()

    async def generate(
        self, *, model: str, messages: list[dict[str, str]], structured: bool = False
    ):
        return GenerationResult('{"expert":"coding","confidence":1,"reason":"code"}', model)

    async def stream(self, *, model: str, messages: list[dict[str, str]], **_options):
        self.generating.set()
        await asyncio.Event().wait()
        yield  # pragma: no cover - makes this an async generator

    async def health(self):
        return RuntimeHealth(True)

    async def list_models(self):
        return []

    async def unload(self, model: str):
        return None


async def test_cancelling_stream_preserves_asyncio_cancellation(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'cancel.db'}")
    gateway = BlockingGateway()
    models = build_model_registry(settings)
    repository = ChatRepository(settings)
    router = RouterService(gateway, models["router"], settings)
    orchestrator = Orchestrator(
        settings=settings, gateway=gateway, repository=repository, models=models, router=router
    )

    async def consume() -> None:
        async for _ in orchestrator.stream_chat(
            message="Write Python.", mode="coding", session_id=None
        ):
            pass

    task = asyncio.create_task(consume())
    await asyncio.wait_for(gateway.generating.wait(), timeout=5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert task.cancelled()
    sessions = repository.list_sessions()
    assert len(sessions) == 1
    loaded = repository.get_session(sessions[0].id)
    assert loaded is not None
    # The user's prompt is kept; no assistant row is invented for the interrupted turn.
    assert [message.role for message in loaded.messages] == ["user"]
