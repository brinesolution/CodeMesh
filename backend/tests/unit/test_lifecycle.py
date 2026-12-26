import pytest

from app.models import lifecycle as lifecycle_module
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


class Computer:
    """RAM that grows back when a model is unloaded."""

    def __init__(self, free: float, *, gain: float = 0.0) -> None:
        self.free = free
        self.gain = gain
        self.unloaded: list[str] = []
        self.failing: set[str] = set()

    async def unload(self, model: str) -> None:
        if model in self.failing:
            raise RuntimeError("busy")
        self.unloaded.append(model)
        self.free += self.gain


@pytest.fixture(autouse=True)
def _short_waits(monkeypatch) -> None:
    monkeypatch.setattr(lifecycle_module, "RELEASE_WAIT_SECONDS", 0.02)
    monkeypatch.setattr(lifecycle_module, "RELEASE_POLL_SECONDS", 0.01)


async def _after_answers(computer: Computer, minimum: float = 12.0) -> ModelLifecycle:
    lifecycle = ModelLifecycle(
        computer,
        protected_models=lambda: {"router"},
        min_free_ram_percent=minimum,
        free_ram=lambda: computer.free,
    )
    free, computer.free = computer.free, 100.0
    for model in ("chat", "stem", "code"):
        await lifecycle.prepare_specialist(model)
    computer.free = free
    return lifecycle


@pytest.mark.asyncio
@pytest.mark.parametrize(("free", "minimum"), [(40.0, 12.0), (1.0, 0.0)])
async def test_models_stay_loaded_with_enough_ram_or_when_turned_off(free, minimum) -> None:
    computer = Computer(free)
    lifecycle = await _after_answers(computer, minimum)

    assert await lifecycle.release_memory() == []
    assert computer.unloaded == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("gain", "expected"),
    [
        (10.0, ["chat"]),
        (4.0, ["chat", "stem", "router"]),
        (0.0, ["chat", "stem", "router", "code"]),
    ],
)
async def test_low_ram_unloads_only_as_much_as_needed_and_the_current_model_last(
    gain, expected
) -> None:
    computer = Computer(3.0, gain=gain)
    lifecycle = await _after_answers(computer)

    assert await lifecycle.release_memory() == expected


@pytest.mark.asyncio
async def test_low_ram_makes_room_before_another_specialist_loads() -> None:
    computer = Computer(40.0)
    lifecycle = await _after_answers(computer)
    computer.free = 3.0

    await lifecycle.prepare_specialist("code")
    assert computer.unloaded == ["chat", "stem"]  # idle ones only: not "code", not the router

    await lifecycle.prepare_specialist("stem")
    assert computer.unloaded == ["chat", "stem", "code"]


@pytest.mark.asyncio
async def test_releasing_stops_for_a_new_message_and_survives_a_failed_unload() -> None:
    computer = Computer(3.0)
    computer.failing = {"chat"}
    lifecycle = await _after_answers(computer)

    released = await lifecycle.release_memory(busy=lambda: bool(computer.unloaded))

    assert released == ["stem"]
    assert await lifecycle.release_memory(busy=lambda: True) == []
