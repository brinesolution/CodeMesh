import asyncio
import time

from app.config import Settings
from app.context.intelligence import ContextIntelligence
from app.models.gateway import GenerationResult
from app.models.registry import build_model_registry
from app.routing.schema import ExpertRoute
from app.routing.service import RouterService


class SlowStructuredGateway:
    async def generate(
        self, *, model: str, messages: list[dict[str, str]], structured: bool = False
    ) -> GenerationResult:
        await asyncio.sleep(5)
        return GenerationResult("{}", model)


async def test_background_model_calls_respect_their_deadlines() -> None:
    settings = Settings(context_analysis_timeout_seconds=1.1, memory_update_timeout_seconds=1.1)
    registry = build_model_registry(settings)
    intelligence = ContextIntelligence(SlowStructuredGateway(), registry, settings)

    started = time.perf_counter()
    topic = await intelligence.detect_topic("Calculate the square root of 144.")
    update, _, _, failed = await intelligence.update_memory("I like tea. My name is Asha.")

    assert time.perf_counter() - started < 3.5
    assert topic is None
    assert update.changes == []
    assert failed is True


async def test_router_deadline_returns_deterministic_fallback() -> None:
    settings = Settings(route_timeout_seconds=1.1)
    registry = build_model_registry(settings)
    router = RouterService(SlowStructuredGateway(), registry, settings)

    started = time.perf_counter()
    result = await router.route("Write a Python function to calculate a square root.")
    elapsed = time.perf_counter() - started

    assert elapsed < 2.0
    assert result.expert is ExpertRoute.CODING
    assert result.routing_fallback is True
    assert result.low_confidence is True
