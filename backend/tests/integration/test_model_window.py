"""A prompt plus its answer must fit the model's window; Ollama silently cuts the start off."""

import pytest

from app.context.tokens import estimate_messages, estimate_tokens, fit_tokens

CODE = "    total = sum(row['price'] * row['count'] for row in rows)  # line {}\n"


def _code(lines: int) -> str:
    return "".join(CODE.format(index) for index in range(lines))


def _fits(app) -> None:
    _, messages, options = app.gateway.stream_calls[-1]
    assert estimate_messages(messages) + options.num_predict <= options.num_ctx
    assert options.num_predict >= options.num_ctx // 4


async def test_a_long_coding_chat_with_a_long_prompt_fits(chat_app) -> None:
    app = chat_app(max_prompt_chars=20000)
    session_id = app.repository.create_session().id
    for index in range(8):
        app.repository.add_message(session_id, role="user", content=f"Question {index} {_code(40)}")
        app.repository.add_message(session_id, role="assistant", content=_code(60))
    prompt = "Review this code:\n" + _code(130)

    events = await app.send(prompt, session_id, mode="coding")

    assert events[-1]["type"] == "done"
    _fits(app)
    messages = app.gateway.stream_calls[-1][1]
    assert messages[0]["role"] == "system"
    assert messages[-1]["content"] == prompt.strip()  # the request itself is never shortened


async def test_background_is_kept_when_there_is_room(chat_app) -> None:
    app = chat_app()
    session_id = app.repository.create_session().id
    app.repository.add_message(session_id, role="user", content="My dog is called Rex.")
    app.repository.add_message(session_id, role="assistant", content="Nice name!")

    await app.send("What is my dog called?", session_id)

    _, messages, options = app.gateway.stream_calls[-1]
    assert "My dog is called Rex." in [item["content"] for item in messages]
    assert options.num_predict == app.settings.max_new_tokens


@pytest.mark.parametrize(
    "text",
    ["समिति ने तय किया कि इमारत खुलनी चाहिए। " * 200, "3.14159 " * 1400],
    ids=["hindi", "digits"],
)
async def test_a_message_that_cannot_fit_is_refused_and_not_saved(chat_app, text) -> None:
    app = chat_app()
    assert len(text) < app.settings.max_prompt_chars

    events = await app.send(text)

    assert [event["type"] for event in events] == ["error"]
    assert events[0]["data"]["code"] == "INPUT_TOO_LONG"
    assert app.repository.list_sessions() == []


async def test_the_limit_is_named_when_a_message_has_too_many_characters(chat_app) -> None:
    app = chat_app(max_prompt_chars=1000)
    events = await app.send("a" * 1500)
    assert events[0]["data"]["message"] == "This message has 1,500 characters; the limit is 1,000."


async def test_a_long_message_reaches_the_router_shortened(chat_app) -> None:
    app = chat_app()
    await app.send("Please fix this:\n" + _code(130) + "It should be faster.", mode="auto")
    routed = app.gateway.generate_calls[0][-1]["content"]
    assert estimate_tokens(routed) < 1700
    assert routed.startswith("Please fix this")
    assert routed.endswith("It should be faster.")


def test_fitting_keeps_short_text_and_shortens_long_text() -> None:
    assert fit_tokens("hello", 10) == "hello"
    assert estimate_tokens(fit_tokens("9" * 5000, 300)) <= 300
