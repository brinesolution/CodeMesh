import json

import pytest

from app.config import Settings
from app.core.orchestrator import Orchestrator
from app.models.gateway import GenerationOptions, GenerationResult, RuntimeHealth, StreamChunk
from app.models.registry import build_model_registry
from app.persistence.repository import ChatRepository
from app.routing.schema import ExpertRoute
from app.routing.service import RouterService

ROUTE_CODING = '{"expert":"coding","confidence":1,"reason":"code"}'


class ScriptedGateway:
    """Router/context calls get fixed JSON; each specialist stream replays the next script."""

    def __init__(self, scripts: list[list[str]], router_json: str = ROUTE_CODING) -> None:
        self.scripts = scripts
        self.router_json = router_json
        self.generate_messages: list[list[dict[str, str]]] = []
        self.stream_calls: list[tuple[str, list[dict[str, str]], GenerationOptions | None]] = []

    async def generate(self, *, model, messages, structured=False):
        self.generate_messages.append(messages)
        return GenerationResult(self.router_json, model)

    async def stream(self, *, model, messages, options=None):
        index = len(self.stream_calls)
        self.stream_calls.append((model, messages, options))
        for text in self.scripts[min(index, len(self.scripts) - 1)]:
            yield StreamChunk(text=text)
        yield StreamChunk(done=True)

    async def health(self):
        return RuntimeHealth(True)

    async def list_models(self):
        return []

    async def unload(self, model):
        return None


def _build(tmp_path, gateway, **settings_overrides):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'quality.db'}", **settings_overrides)
    models = build_model_registry(settings)
    repository = ChatRepository(settings)
    router = RouterService(gateway, models, settings)
    orchestrator = Orchestrator(
        settings=settings, gateway=gateway, repository=repository, models=models, router=router
    )
    return orchestrator, repository


async def _collect(orchestrator, **kwargs):
    events = [event async for event in orchestrator.stream_chat(**kwargs)]
    await orchestrator.shutdown()
    return events


async def test_invalid_python_is_repaired_once_and_replaces_the_streamed_answer(tmp_path) -> None:
    broken = "```python\ndef add(a, b:\n    return a + b\n```"
    fixed = "```python\ndef add(a, b):\n    return a + b\n```"
    gateway = ScriptedGateway([[broken], [fixed]])
    orchestrator, repository = _build(tmp_path, gateway)

    events = await _collect(
        orchestrator, message="Write add in Python.", mode="coding", session_id=None
    )

    types = [event["type"] for event in events]
    assert {"status", "replace", "validation", "done"} <= set(types)
    assert any(e["type"] == "status" and e["data"].get("state") == "repairing" for e in events)
    replace = next(e for e in events if e["type"] == "replace")
    assert replace["data"]["text"] == fixed
    validation = next(e for e in events if e["type"] == "validation")["data"]
    assert validation["status"] == "valid"
    assert "fixed automatically" in validation["detail"]
    session = repository.get_session(events[0]["data"]["session_id"])
    assert [m.content for m in session.messages if m.role == "assistant"] == [fixed]
    # The repair call showed the specialist its own failed answer plus the check result.
    repair_messages = gateway.stream_calls[1][1]
    assert repair_messages[-2] == {"role": "assistant", "content": broken}
    assert "syntax error" in repair_messages[-1]["content"].lower()
    assert len(gateway.stream_calls) == 2


async def test_failed_repair_keeps_the_original_answer_and_invalid_status(tmp_path) -> None:
    broken = "```python\ndef add(a, b:\n```"
    gateway = ScriptedGateway([[broken], [broken]])
    orchestrator, _ = _build(tmp_path, gateway)

    events = await _collect(
        orchestrator, message="Write add in Python.", mode="coding", session_id=None
    )

    assert not any(e["type"] == "replace" for e in events)
    assert next(e for e in events if e["type"] == "validation")["data"]["status"] == "invalid"
    assert next(e for e in events if e["type"] == "done")["data"]["message"] == broken


async def test_auto_repair_can_be_disabled(tmp_path) -> None:
    gateway = ScriptedGateway([["```python\ndef x(:\n```"]])
    orchestrator, _ = _build(tmp_path, gateway, auto_repair_enabled=False)

    await _collect(orchestrator, message="Write x in Python.", mode="coding", session_id=None)

    assert len(gateway.stream_calls) == 1


async def test_reasoning_spans_never_reach_the_client_or_the_database(tmp_path) -> None:
    gateway = ScriptedGateway([["<think>plan the answer</think>", "\n\nHello", " there."]])
    orchestrator, repository = _build(tmp_path, gateway)

    events = await _collect(
        orchestrator, message="Say hello.", mode="conversation", session_id=None
    )

    streamed = "".join(e["data"]["text"] for e in events if e["type"] == "token")
    assert streamed == "Hello there."
    assert "think" not in json.dumps(events)
    stored = repository.get_session(events[0]["data"]["session_id"]).messages
    assert [m.content for m in stored if m.role == "assistant"] == ["Hello there."]


async def test_empty_model_response_is_reported_and_not_persisted(tmp_path) -> None:
    gateway = ScriptedGateway([["<think>only thinking</think>"]])
    orchestrator, repository = _build(tmp_path, gateway)

    events = await _collect(
        orchestrator, message="Say hello.", mode="conversation", session_id=None
    )

    error = next(e for e in events if e["type"] == "error")
    assert error["data"]["code"] == "EMPTY_RESPONSE"
    assert not any(e["type"] == "done" for e in events)
    session_id = events[0]["data"]["session_id"]
    assert [m.role for m in repository.get_session(session_id).messages] == ["user"]


@pytest.mark.parametrize(
    ("mode", "expected_temperature"), [("coding", 0.2), ("stem", 0.2), ("conversation", 0.6)]
)
async def test_each_specialist_gets_its_own_temperature_and_a_sized_context_window(
    tmp_path, mode, expected_temperature
) -> None:
    gateway = ScriptedGateway([["Fine."]])
    orchestrator, _ = _build(tmp_path, gateway)

    await _collect(orchestrator, message="Please help.", mode=mode, session_id=None)

    options = gateway.stream_calls[0][2]
    assert options.temperature == expected_temperature
    assert options.num_ctx == orchestrator.settings.specialist_num_ctx
    assert options.num_predict == orchestrator.settings.max_new_tokens


async def test_auto_routing_receives_recent_turns_and_the_previous_specialist(tmp_path) -> None:
    gateway = ScriptedGateway([["First answer."], ["Second answer."]])
    orchestrator, _ = _build(tmp_path, gateway)

    first = await _collect(
        orchestrator, message="Write a Python add function.", mode="auto", session_id=None
    )
    session_id = first[0]["data"]["session_id"]
    router_calls_before = len(gateway.generate_messages)
    await _collect(orchestrator, message="Now explain that.", mode="auto", session_id=session_id)

    second_router_prompt = next(
        messages
        for messages in gateway.generate_messages[router_calls_before:]
        if "CURRENT REQUEST TO CLASSIFY" in messages[-1]["content"]
    )[-1]["content"]
    assert "Write a Python add function." in second_router_prompt
    assert "assistant: First answer." in second_router_prompt
    assert second_router_prompt.endswith("Now explain that.")


async def test_a_new_subject_is_routed_without_the_chat_before_it(tmp_path) -> None:
    """A chat about code must not pull every later question to the coding expert."""
    gateway = ScriptedGateway([["First answer."], ["Second answer."]])
    orchestrator, _ = _build(tmp_path, gateway)
    first = await _collect(
        orchestrator, message="Write a Python add function.", mode="auto", session_id=None
    )
    calls_before = len(gateway.generate_messages)
    question = "Which cities in Italy are worth a visit?"
    await _collect(
        orchestrator, message=question, mode="auto", session_id=first[0]["data"]["session_id"]
    )

    router_prompt = gateway.generate_messages[calls_before][-1]["content"]
    assert router_prompt == question


async def test_unsure_followup_stays_on_the_previous_specialist(tmp_path) -> None:
    unsure_stem = '{"expert":"stem","confidence":0.2,"reason":"maybe math"}'
    gateway = ScriptedGateway([["ok"]], router_json=unsure_stem)
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'sticky.db'}")
    service = RouterService(gateway, build_model_registry(settings), settings)

    result = await service.route("Now do it again.", previous_expert=ExpertRoute.CODING)
    assert result.expert is ExpertRoute.CODING
    assert result.routing_fallback is True

    standalone = await service.route("What is the derivative of x squared over time?")
    assert standalone.expert is ExpertRoute.STEM  # no previous specialist: the router decides


async def test_confident_router_is_not_overridden_by_the_sticky_rule(tmp_path) -> None:
    confident_stem = '{"expert":"stem","confidence":0.95,"reason":"math"}'
    gateway = ScriptedGateway([["ok"]], router_json=confident_stem)
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'sticky2.db'}")
    service = RouterService(gateway, build_model_registry(settings), settings)

    result = await service.route("Now calculate it again.", previous_expert=ExpertRoute.CODING)
    assert result.expert is ExpertRoute.STEM


async def test_identical_earlier_message_is_kept_and_only_the_current_prompt_is_excluded(
    tmp_path,
) -> None:
    gateway = ScriptedGateway([["Sure."]])
    orchestrator, repository = _build(tmp_path, gateway)
    session = repository.create_session()
    repository.add_message(session.id, role="user", content="yes")
    repository.add_message(session.id, role="assistant", content="Do you want tests?")
    repository.add_message(session.id, role="user", content="yes")  # the current prompt (same text)
    current = repository.recent_messages(session.id, 1)[0]
    analysis = orchestrator._analyze_context(  # noqa: SLF001
        session.id,
        "yes",
        orchestrator.context_settings.effective(orchestrator.context_settings.get()),
    )

    package = orchestrator.context.build_specialist_context(
        session.id, 5000, "yes", analysis, current_message_id=current.id
    )

    assert [m["content"] for m in package.recent_messages] == ["yes", "Do you want tests?"]
    assert package.current_message == "yes"
