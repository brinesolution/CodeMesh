import asyncio

from app.core.errors import OllamaUnavailable


async def test_regenerate_replaces_the_answer_without_repeating_the_prompt(chat_app) -> None:
    app = chat_app()
    app.gateway.answers = [["First answer."], ["Better answer."]]
    session_id = app.repository.create_session().id
    await app.send("Explain tides.", session_id)

    events = await app.send("Explain tides.", session_id, regenerate=True)

    assert events[-1]["type"] == "done"
    assert app.history(session_id) == [("user", "Explain tides."), ("assistant", "Better answer.")]
    # The specialist must not be shown the answer it is replacing.
    prompt = [message["content"] for message in app.gateway.stream_calls[1][1]]
    assert not any("First answer." in content for content in prompt)
    assert prompt.count("Explain tides.") == 1


async def test_failed_regenerate_keeps_the_original_answer(chat_app) -> None:
    app = chat_app()
    app.gateway.answers = [["Good answer."], ["Half", OllamaUnavailable("gone")]]
    session_id = app.repository.create_session().id
    await app.send("Explain tides.", session_id)

    events = await app.send("Explain tides.", session_id, regenerate=True)

    assert events[-1]["type"] == "error"
    assert app.history(session_id) == [("user", "Explain tides."), ("assistant", "Good answer.")]


async def test_retry_after_a_failed_turn_reuses_the_stored_prompt(chat_app) -> None:
    app = chat_app()
    app.gateway.answers = [[OllamaUnavailable("gone")], ["Recovered."]]
    session_id = app.repository.create_session().id
    await app.send("Explain tides.", session_id)
    assert app.history(session_id) == [("user", "Explain tides.")]

    await app.send("Explain tides.", session_id, regenerate=True)

    assert app.history(session_id) == [("user", "Explain tides."), ("assistant", "Recovered.")]


async def test_retry_of_a_prompt_that_was_never_stored_does_not_answer_an_older_one(
    chat_app,
) -> None:
    app = chat_app()
    app.gateway.answers = [["About tides."], ["About volcanoes."]]
    session_id = app.repository.create_session().id
    await app.send("Explain tides.", session_id)

    await app.send("Explain volcanoes.", session_id, regenerate=True)

    assert app.history(session_id) == [
        ("user", "Explain tides."),
        ("assistant", "About tides."),
        ("user", "Explain volcanoes."),
        ("assistant", "About volcanoes."),
    ]


async def test_the_configured_number_of_recent_turns_is_really_sent(chat_app) -> None:
    app = chat_app(context_turns=3)
    session_id = app.repository.create_session().id
    for index in range(5):
        app.repository.add_message(session_id, role="user", content=f"question {index}")
        app.repository.add_message(session_id, role="assistant", content=f"reply {index}")

    await app.send("next", session_id)

    dialogue = [m["content"] for m in app.gateway.stream_calls[0][1] if m["role"] != "system"]
    assert dialogue == [
        *(text for index in (2, 3, 4) for text in (f"question {index}", f"reply {index}")),
        "next",
    ]


async def test_deleting_a_chat_while_it_answers_leaves_no_orphan_message(chat_app) -> None:
    app = chat_app()
    session_id = app.repository.create_session().id
    events = []
    async for event in app.orchestrator.stream_chat(
        message="Hello there friend", mode="conversation", session_id=session_id
    ):
        events.append(event)
        if event["type"] == "token":
            app.repository.delete_session(session_id)
            await asyncio.sleep(0)

    assert events[-1]["data"]["code"] == "SESSION_NOT_FOUND"
    assert app.repository.all_messages(session_id) == []
