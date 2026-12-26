import pytest

from app.models.lifecycle import ModelLifecycle


class LifecycleGateway:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.unloaded: list[str] = []

    async def unload(self, model: str) -> None:
        self.unloaded.append(model)
        if self.error:
            raise self.error


async def _switch(lifecycle: ModelLifecycle) -> None:
    for model in ("smollm2:1.7b", "smollm2:1.7b", "qwen3:1.7b"):
        await lifecycle.prepare_specialist(model)


@pytest.mark.asyncio
async def test_a_switch_leaves_the_previous_specialist_to_ollama() -> None:
    gateway = LifecycleGateway()
    lifecycle = ModelLifecycle(gateway)

    await _switch(lifecycle)

    assert lifecycle.active_specialist == "qwen3:1.7b"
    assert gateway.unloaded == []


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [None, RuntimeError("busy")])
async def test_the_previous_specialist_can_be_unloaded_on_request(error) -> None:
    gateway = LifecycleGateway(error)
    lifecycle = ModelLifecycle(gateway, unload_previous=True)

    await _switch(lifecycle)

    assert lifecycle.active_specialist == "qwen3:1.7b"
    assert gateway.unloaded == ["smollm2:1.7b"]
