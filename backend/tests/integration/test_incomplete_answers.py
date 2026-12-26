"""An answer that was cut off must be stored and shown as cut off."""

from app.core.errors import GenerationFailed
from app.models.gateway import StreamChunk


def _stored(app, session_id):
    return [m for m in app.repository.all_messages(session_id) if m.role == "assistant"]


async def test_an_answer_at_the_length_limit_is_marked_and_never_repaired(chat_app) -> None:
    app = chat_app()
    half = "```python\ndef add(a, b):\n    return a +"
    app.gateway.answers = [[half, StreamChunk(done=True, done_reason="length")]]

    events = await app.send("Write add in Python.", mode="coding")

    done = events[-1]["data"]
    assert done["validation"]["status"] == "truncated"
    assert len(app.gateway.stream_calls) == 1
    assert _stored(app, done["session_id"])[0].validation_status == "truncated"


async def test_a_model_crash_keeps_the_partial_text_as_interrupted(chat_app) -> None:
    app = chat_app()
    app.gateway.answers = [["Half an answer", GenerationFailed("runner terminated")]]

    events = await app.send("Explain tides please.")

    assert events[-1] == {
        "type": "error",
        "data": {"code": "GENERATION_FAILED", "message": "runner terminated"},
    }
    stored = _stored(app, events[0]["data"]["session_id"])
    assert [(m.content, m.validation_status) for m in stored] == [
        ("Half an answer", "interrupted")
    ]


async def test_closing_the_stream_between_two_tokens_keeps_the_partial_text(chat_app) -> None:
    app = chat_app()
    app.gateway.answers = [["Half an", " answer", " that goes on"]]
    session_id = app.repository.create_session().id
    stream = app.orchestrator.stream_chat(
        message="Explain tides please.", mode="conversation", session_id=session_id
    )
    async for event in stream:
        if event["type"] == "token" and event["data"]["text"] == " answer":
            break
    await stream.aclose()

    assert [(m.content, m.validation_status) for m in _stored(app, session_id)] == [
        ("Half an answer", "interrupted")
    ]
    assert app.orchestrator._active_streams == set()  # noqa: SLF001


async def test_a_reply_spent_on_hidden_reasoning_is_explained(chat_app) -> None:
    app = chat_app(specialist_thinking="auto")
    app.gateway.answers = [
        [StreamChunk(thinking=True), StreamChunk(done=True, done_reason="length")]
    ]
    events = await app.send("Explain tides please.")
    assert events[-1]["data"]["code"] == "EMPTY_RESPONSE"
    assert "hidden reasoning" in events[-1]["data"]["message"]
    assert {"type": "status", "data": {"state": "thinking"}} in events


async def test_specialists_do_not_think_unless_it_is_enabled(chat_app) -> None:
    off, auto = chat_app(), chat_app(specialist_thinking="auto")
    await off.send("Explain tides please.")
    await auto.send("Explain tides please.")
    assert off.gateway.stream_calls[0][2].think is False
    assert auto.gateway.stream_calls[0][2].think is None
