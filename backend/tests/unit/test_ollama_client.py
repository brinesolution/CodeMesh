"""The Ollama client against a scripted HTTP transport (no Ollama needed)."""

import json
import math

import httpx
import pytest

from app.config import Settings
from app.core.errors import GenerationFailed, ModelNotInstalled, OllamaUnavailable
from app.models.gateway import GenerationOptions
from app.models.ollama_client import OllamaClient

MESSAGES = [{"role": "user", "content": "hi"}]


def _client(handler):
    requests: list[dict] = []

    def record(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        return handler(body)

    return OllamaClient(Settings(), transport=httpx.MockTransport(record)), requests


def _lines(*payloads: dict) -> httpx.Response:
    return httpx.Response(200, text="".join(json.dumps(item) + "\n" for item in payloads))


def _token(text: str) -> dict:
    return {"message": {"content": text}, "done": False}


async def _stream(client: OllamaClient, **options):
    return [
        chunk
        async for chunk in client.stream(
            model="m", messages=MESSAGES, options=GenerationOptions(**options)
        )
    ]


async def test_an_error_in_the_middle_of_a_stream_is_not_a_finished_answer() -> None:
    client, _ = _client(lambda _: _lines(_token("Half"), {"error": "llama runner terminated"}))
    with pytest.raises(GenerationFailed, match="llama runner terminated"):
        await _stream(client)


async def test_a_stream_that_just_ends_is_not_a_finished_answer() -> None:
    client, _ = _client(lambda _: _lines(_token("Half")))
    with pytest.raises(GenerationFailed, match="before the answer was finished"):
        await _stream(client)


async def test_the_length_limit_is_reported() -> None:
    client, _ = _client(
        lambda _: _lines(
            _token("Long"), {"message": {"content": ""}, "done": True, "done_reason": "length"}
        )
    )
    assert (await _stream(client))[-1].done_reason == "length"


async def test_hidden_thinking_is_flagged_but_never_forwarded() -> None:
    client, _ = _client(
        lambda _: _lines(
            {"message": {"content": "", "thinking": "secret plan"}, "done": False},
            _token("Answer"),
            {"message": {"content": ""}, "done": True, "done_reason": "stop"},
        )
    )
    chunks = await _stream(client)
    assert [chunk.thinking for chunk in chunks] == [True, False, False]
    assert "secret" not in repr(chunks)


async def test_structured_calls_never_think_and_accept_a_schema() -> None:
    client, requests = _client(
        lambda _: httpx.Response(200, json={"message": {"content": "{}"}, "done": True})
    )
    await client.generate(model="m", messages=MESSAGES, structured=True)
    await client.generate(model="m", messages=MESSAGES, structured={"type": "object"})
    assert [(body["think"], body["format"]) for body in requests] == [
        (False, "json"),
        (False, {"type": "object"}),
    ]


@pytest.mark.parametrize(("option", "sent"), [(False, False), (None, "absent")])
async def test_the_specialist_think_option_is_passed_on(option, sent) -> None:
    client, requests = _client(lambda _: _lines({"message": {"content": "x"}, "done": True}))
    await _stream(client, think=option)
    assert requests[0].get("think", "absent") == sent


async def test_a_runtime_without_the_think_switch_is_retried_once_and_remembered() -> None:
    def handler(body: dict) -> httpx.Response:
        if "think" in body:
            return httpx.Response(400, json={"error": '"m" does not support thinking'})
        if body["stream"]:
            return _lines({"message": {"content": "ok"}, "done": True})
        return httpx.Response(200, json={"message": {"content": "ok"}, "done": True})

    client, requests = _client(handler)
    assert (await _stream(client, think=False))[0].text == "ok"
    assert (await client.generate(model="m", messages=MESSAGES, structured=True)).text == "ok"
    assert ["think" in body for body in requests] == [True, False, False]


@pytest.mark.parametrize(
    ("response", "error", "text"),
    [
        (httpx.Response(404, json={"error": "model 'm' not found"}), ModelNotInstalled, "install"),
        (
            httpx.Response(500, json={"error": "model requires more system memory (9 GiB)"}),
            GenerationFailed,
            "not enough free memory",
        ),
        (httpx.Response(500, json={"error": "unexpected EOF"}), GenerationFailed, "EOF"),
    ],
)
async def test_errors_from_a_running_ollama_are_named_correctly(response, error, text) -> None:
    client, _ = _client(lambda _: response)
    with pytest.raises(error, match=text):
        await _stream(client)
    with pytest.raises(error, match=text):
        await client.generate(model="m", messages=MESSAGES)


async def test_only_a_missing_connection_is_reported_as_not_running() -> None:
    def refuse(_: dict) -> httpx.Response:
        raise httpx.ConnectError("refused")

    client, _ = _client(refuse)
    with pytest.raises(OllamaUnavailable):
        await _stream(client)


async def test_a_pick_from_a_list_reports_how_sure_the_model_was() -> None:
    def token(text: str, *others: tuple[str, float]) -> dict:
        tops = [{"token": t, "logprob": math.log(p)} for t, p in others]
        return {"token": text, "logprob": -0.1, "top_logprobs": tops}

    client, requests = _client(
        lambda _: httpx.Response(
            200,
            json={
                "message": {"content": '{"expert":"stem"}'},
                "logprobs": [
                    token('{"'),
                    token("expert"),
                    token('":"'),
                    token("st", ("st", 0.6), ("con", 0.2), ("stem", 0.0001), ("zebra", 0.1)),
                    token("em"),
                    token('"}'),
                ],
            },
        )
    )
    schema = {"properties": {"expert": {"enum": ["conversation", "stem", "coding"]}}}

    picked = await client.generate(model="m", messages=[], structured=schema)
    plain = await client.generate(model="m", messages=[], structured=True)

    assert picked.choice_probability == pytest.approx(0.75, abs=0.01)
    assert plain.choice_probability is None
    assert requests[0]["logprobs"] is True
    assert "logprobs" not in requests[1]


async def test_an_older_ollama_without_probabilities_still_works() -> None:
    client, _ = _client(
        lambda _: httpx.Response(200, json={"message": {"content": '{"expert":"stem"}'}})
    )

    result = await client.generate(
        model="m", messages=[], structured={"properties": {"expert": {"enum": ["stem"]}}}
    )

    assert result.text == '{"expert":"stem"}'
    assert result.choice_probability is None
