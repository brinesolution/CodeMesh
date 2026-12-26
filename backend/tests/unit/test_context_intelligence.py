import pytest

from app.config import Settings
from app.context.intelligence import ContextIntelligence
from app.context.schemas import MemoryUpdate, SessionContextState, SummaryUpdate
from app.models.gateway import GenerationResult, RuntimeHealth, StreamChunk
from app.models.registry import build_model_registry


class IntelligenceGateway:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.outputs = [
            '{"topic":"Projectile calculator"}',
            '{"kind":"decision"}',
            '{"summary":"The user is building a projectile calculator in Java."}',
        ]

    async def generate(
        self, *, model: str, messages: list[dict[str, str]], structured: bool = False
    ):
        self.calls.append((model, messages[-1]["content"]))
        return GenerationResult(self.outputs.pop(0), model)

    async def stream(self, *, model: str, messages: list[dict[str, str]], **_options):
        yield StreamChunk(done=True)

    async def health(self):
        return RuntimeHealth(True)

    async def list_models(self):
        return []

    async def unload(self, model: str):
        return None


def _intelligence(**overrides) -> tuple[ContextIntelligence, IntelligenceGateway]:
    settings = Settings(**overrides)
    gateway = IntelligenceGateway()
    return ContextIntelligence(gateway, build_model_registry(settings), settings), gateway


async def test_all_context_tasks_resolve_the_current_router_assignment() -> None:
    settings = Settings()
    registry = build_model_registry(settings)
    gateway = IntelligenceGateway()
    intelligence = ContextIntelligence(gateway, registry, settings)

    topic = await intelligence.detect_topic("Which calculator inputs are needed here?")
    registry.assign_model("router", "qwen3:1.7b")
    memory, memory_latency, memory_model, memory_fallback = await intelligence.update_memory(
        "We will use Java for it."
    )
    summary, summary_latency, summary_model, summary_fallback = await intelligence.update_summary(
        SessionContextState(), ["Use Java."], 1
    )

    assert topic == "Projectile calculator"
    assert isinstance(memory, MemoryUpdate)
    assert [(item.category, item.text) for item in memory.changes] == [
        ("decisions", "We will use Java for it.")
    ]
    assert isinstance(summary, SummaryUpdate)
    assert memory_latency >= 0
    assert summary_latency >= 0
    assert memory_model == "qwen3:1.7b"
    assert summary_model == "qwen3:1.7b"
    assert not any((memory_fallback, summary_fallback))
    assert [model for model, _ in gateway.calls] == ["qwen3:0.6b", "qwen3:1.7b", "qwen3:1.7b"]


def test_analysis_never_calls_a_model_and_bounds_the_recent_window() -> None:
    intelligence, gateway = _intelligence(context_turns=4)

    analysis = intelligence.analyze(
        "Continue that", SessionContextState(summary="Existing summary")
    )

    assert gateway.calls == []
    assert analysis.reference_detected is True
    assert analysis.requires_history is True
    assert analysis.requires_summary is True
    assert analysis.recent_turns_needed == 4
    assert analysis.relevant_memory_ids == []


def test_analysis_identifies_an_announced_project() -> None:
    intelligence, _ = _intelligence()

    analysis = intelligence.analyze(
        "I am building a projectile-motion calculator with maximum height and range.",
        SessionContextState(current_topic="Cooking"),
    )

    assert analysis.topic == "Projectile Motion Calculator"


def test_historical_request_requires_prior_context_and_summary() -> None:
    intelligence, _ = _intelligence()

    analysis = intelligence.analyze(
        "What was the historical language and gravity change?",
        SessionContextState(summary="A prior project summary."),
    )

    assert analysis.reference_detected is True
    assert analysis.requires_history is True
    assert analysis.requires_summary is True


def test_deterministic_reference_detector_catches_artifact_references() -> None:
    intelligence, _ = _intelligence(context_turns=6)

    analysis = intelligence.analyze(
        "Explain the function in exactly three short bullet points.", SessionContextState()
    )

    assert analysis.reference_detected is True
    assert analysis.requires_history is True
    assert analysis.recent_turns_needed == 6


@pytest.mark.parametrize("reply", ["{}", '{"topic":""}', '{"topic":3}', "no json"])
async def test_an_unusable_topic_is_ignored(reply: str) -> None:
    intelligence, gateway = _intelligence()
    gateway.outputs = [reply, reply]

    assert await intelligence.detect_topic("Why is the sky blue today?") is None


async def test_a_followup_keeps_the_current_topic_without_a_model_call() -> None:
    intelligence, gateway = _intelligence()

    assert await intelligence.detect_topic("Now explain that again please") is None
    assert gateway.calls == []


@pytest.mark.parametrize(
    "message",
    [
        "Now explain that.",
        "Do it again.",
        "Make it faster",
        "Modify the earlier function to raise ValueError.",
        "What did we decide about the database?",
        "Go back to the calculator and continue.",
        "Use the same approach as above.",
    ],
)
def test_reference_detection_catches_real_followups(message: str) -> None:
    from app.context.intelligence import _has_context_reference

    assert _has_context_reference(message) is True


@pytest.mark.parametrize(
    "message",
    [
        "What is the capital of France?",
        "I think that Python is a great first language for people who are new to programming.",
        "Write a function that checks whether this string is a palindrome ignoring case.",
        "Explain how it feels to learn a new language as an adult, in three paragraphs.",
        "Review this:\n```python\ndef f(x):\n    return x\n```",
        "Before you answer, list three facts about Mars.",
    ],
)
def test_reference_detection_ignores_pronouns_in_standalone_requests(message: str) -> None:
    from app.context.intelligence import _has_context_reference

    assert _has_context_reference(message) is False
