"""Shared fakes. A test asks for ``chat_app`` and scripts what the fake local models return."""

import asyncio
import os
from collections.abc import Callable

import pytest

from app.config import Settings
from app.core.orchestrator import Orchestrator
from app.models.gateway import GenerationOptions, GenerationResult, RuntimeHealth, StreamChunk
from app.models.registry import build_model_registry
from app.persistence.repository import ChatRepository
from app.routing.service import RouterService

# Importing app.main builds the default app. Keep it away from the real chats, and let FastAPI's
# TestClient (host "testserver") through the local-only check.
os.environ["CODEMESH_DATABASE_URL"] = (
    "sqlite:///file:codemesh-tests?mode=memory&cache=shared&uri=true"
)
os.environ["CODEMESH_ALLOWED_HOSTS"] = "testserver"
# No test may talk to a real Ollama that happens to run on this computer.
os.environ["CODEMESH_WARM_ROUTER_ON_STARTUP"] = "false"
# How much RAM is free on this computer must not decide what a test sees.
os.environ["CODEMESH_MIN_FREE_RAM_PERCENT"] = "0"


class FakeGateway:
    """Replays one scripted answer per specialist call; an exception in a script is raised."""

    def __init__(self) -> None:
        self.answers: list[list[object]] = [["Answer."]]
        self.router_json = '{"expert":"conversation","confidence":1,"reason":"chat"}'
        self.memory_json = '{"kind":"none"}'
        self.summary_json = '{"summary":"An earlier part of the conversation."}'
        self.topic_json = '{"topic":"General chat"}'
        self.generate_calls: list[list[dict[str, str]]] = []
        self.stream_calls: list[tuple[str, list[dict[str, str]], GenerationOptions | None]] = []

    async def generate(self, *, model, messages, structured=False):
        self.generate_calls.append(messages)
        system = messages[0]["content"]
        for marker, payload in (
            ("Name the subject", self.topic_json),
            ("Sort one sentence", self.memory_json),
            ("session summarizer", self.summary_json),
        ):
            if marker in system:
                if isinstance(payload, Exception):
                    raise payload
                return GenerationResult(payload, model)
        return GenerationResult(self.router_json, model)

    async def stream(self, *, model, messages, options=None):
        index = min(len(self.stream_calls), len(self.answers) - 1)
        self.stream_calls.append((model, messages, options))
        for part in self.answers[index]:
            if isinstance(part, Exception):
                raise part
            if isinstance(part, StreamChunk):
                yield part
                if part.done:
                    return
                continue
            yield StreamChunk(text=str(part))
            await asyncio.sleep(0)
        yield StreamChunk(done=True)

    async def health(self):
        return RuntimeHealth(True)

    async def list_models(self):
        return []

    async def unload(self, model):
        return None


class ChatApp:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.gateway = FakeGateway()
        self.models = build_model_registry(settings)
        self.repository = ChatRepository(settings)
        self.orchestrator = Orchestrator(
            settings=settings,
            gateway=self.gateway,
            repository=self.repository,
            models=self.models,
            router=RouterService(self.gateway, self.models, settings),
        )

    async def send(self, message: str, session_id: str | None = None, **kwargs) -> list[dict]:
        kwargs.setdefault("mode", "conversation")
        return [
            event
            async for event in self.orchestrator.stream_chat(
                message=message, session_id=session_id, **kwargs
            )
        ]

    async def settle(self, session_id: str) -> None:
        """Wait for the background memory and summary work of the last turn."""
        task = self.orchestrator._maintenance_tasks.get(session_id)  # noqa: SLF001
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)

    def history(self, session_id: str) -> list[tuple[str, str]]:
        return [(m.role, m.content) for m in self.repository.all_messages(session_id)]


@pytest.fixture
async def chat_app(tmp_path):
    """Factory for an isolated orchestrator with a scratch database and a scripted gateway."""
    built: list[ChatApp] = []

    def build(**overrides) -> ChatApp:
        database = f"sqlite:///{tmp_path / f'app-{len(built)}.db'}"
        app = ChatApp(Settings(database_url=database, **overrides))
        built.append(app)
        return app

    yield build
    for app in built:
        await app.orchestrator.shutdown()


ChatAppFactory = Callable[..., ChatApp]
