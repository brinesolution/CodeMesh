"""The rolling summary, memory and rebuild must never lose what was already stored."""

import asyncio

import pytest

from app.context.schemas import MemoryChange, MemoryUpdate, SummaryUpdate
from app.core.errors import ContextRebuildFailed, OllamaUnavailable, SessionBusy

GOOD = '{"summary":"The user is planning a trip to Oslo in June."}'


def _long_chat(app, turns: int = 6) -> str:
    session_id = app.repository.create_session().id
    for index in range(turns):
        app.repository.add_message(session_id, role="user", content=f"question {index}")
        app.repository.add_message(session_id, role="assistant", content=f"reply {index}")
    return session_id


@pytest.mark.parametrize(
    "bad",
    [
        "{}",
        '{"summary":""}',
        '{"summary":"   "}',
        '{"summary":"compact summary"}',
        '{"summary":"<the full updated summary>"}',
        '{"summary":null,"a":1}',
        "not json at all",
        OllamaUnavailable("gone"),
    ],
)
async def test_a_failed_summary_keeps_the_old_one_and_retries_the_same_messages(
    chat_app, bad
) -> None:
    app = chat_app(context_turns=1, summary_trigger_turns=2)
    session_id = _long_chat(app)
    memory = app.orchestrator.context_memory
    first = app.repository.all_messages(session_id)[1].id
    memory.apply_summary_update(
        session_id,
        SummaryUpdate(summary="Old summary."),
        through_message_id=first,
        router_model="m",
    )

    app.gateway.summary_json = bad
    await app.send("Another question please", session_id)
    await app.settle(session_id)

    state = memory.get(session_id)
    assert state.summary == "Old summary."
    assert state.summary_through_message_id == first
    assert app.repository.list_maintenance_runs(session_id)[-1].summary_status == "failed"

    app.gateway.summary_json = GOOD  # the model recovers: nothing was skipped in between
    await app.send("One more question please", session_id)
    await app.settle(session_id)
    summarizer_input = next(
        call[1]["content"] for call in reversed(app.gateway.generate_calls)
        if "summar" in call[0]["content"]
    )
    assert "question 1" in summarizer_input and "reply 4" in summarizer_input
    assert memory.get(session_id).summary.startswith("The user is planning a trip")


async def test_a_summary_under_another_key_is_still_used(chat_app) -> None:
    app = chat_app(context_turns=1, summary_trigger_turns=2)
    session_id = _long_chat(app)
    app.gateway.summary_json = '{"compact_summary":"They compared two laptops."}'
    await app.send("Another question please", session_id)
    await app.settle(session_id)
    assert app.orchestrator.context_memory.get(session_id).summary == "They compared two laptops."


async def test_a_much_shorter_new_summary_is_added_instead_of_replacing_the_old_one(
    chat_app,
) -> None:
    app = chat_app(context_turns=1, summary_trigger_turns=2)
    session_id = _long_chat(app)
    memory = app.orchestrator.context_memory
    old = "The budget is 84,000. " * 30
    memory.apply_summary_update(
        session_id, SummaryUpdate(summary=old), through_message_id=1, router_model="m"
    )
    memory.apply_summary_update(
        session_id, SummaryUpdate(summary="They asked about tests."), through_message_id=4,
        router_model="m",
    )
    summary = memory.get(session_id).summary
    assert "84,000" in summary and "asked about tests" in summary


async def test_a_backlog_is_summarized_in_pieces_that_fit_the_model(chat_app) -> None:
    app = chat_app(context_turns=1, summary_trigger_turns=2)
    session_id = app.repository.create_session().id
    for index in range(20):
        app.repository.add_message(session_id, role="user", content=f"q{index} " + "x" * 4000)
        app.repository.add_message(session_id, role="assistant", content="y" * 4000)
    batch = app.orchestrator.context_memory.summary_batch(session_id)
    assert batch is not None
    assert 2 <= len(batch.messages) < 38
    assert sum(len(line) for line in batch.lines) < 3 * app.settings.structured_num_ctx


# ---- rebuild -----------------------------------------------------------------------------------


@pytest.mark.parametrize("broken", ["summary_json", "memory_json"])
async def test_a_failed_rebuild_changes_nothing(chat_app, broken) -> None:
    app = chat_app(context_turns=1, summary_trigger_turns=2)
    session_id = _long_chat(app)
    memory = app.orchestrator.context_memory
    memory.apply_memory_update(
        session_id,
        MemoryUpdate(changes=[MemoryChange(category="facts", text="The budget is 84,000.")]),
        source_message_id=1,
        router_model="m",
    )
    memory.apply_summary_update(
        session_id, SummaryUpdate(summary="Old summary."), through_message_id=2, router_model="m"
    )
    before = memory.get(session_id)
    events_before = len(app.repository.list_memory_events(session_id))

    setattr(app.gateway, broken, OllamaUnavailable("gone"))
    with pytest.raises(ContextRebuildFailed):
        await app.orchestrator.rebuild_context(session_id)

    assert memory.get(session_id) == before
    assert len(app.repository.list_memory_events(session_id)) == events_before


async def test_rebuild_does_not_duplicate_the_memory_history(chat_app) -> None:
    app = chat_app(context_turns=1, summary_trigger_turns=2)
    app.gateway.memory_json = (
        '{"changes":[{"category":"facts","text":"Likes tea."}],"memory_worthy":true}'
    )
    session_id = _long_chat(app)
    await app.orchestrator.rebuild_context(session_id)
    await app.orchestrator.rebuild_context(session_id)
    assert len(app.repository.list_memory_events(session_id)) == 1


async def test_rebuild_is_refused_while_the_chat_is_answering(chat_app) -> None:
    app = chat_app(session_busy_wait_seconds=0.05)
    session_id = _long_chat(app)
    app.orchestrator._active_streams.add(session_id)  # noqa: SLF001
    with pytest.raises(SessionBusy):
        await app.orchestrator.rebuild_context(session_id)


# ---- stored memory -----------------------------------------------------------------------------


async def test_memory_limits_above_the_defaults_do_not_erase_memory(chat_app) -> None:
    app = chat_app(memory_max_facts=60)
    session_id = app.repository.create_session().id
    memory = app.orchestrator.context_memory
    for index in range(40):
        memory.apply_memory_update(
            session_id,
            MemoryUpdate(changes=[MemoryChange(category="facts", text=f"Fact number {index}.")]),
            source_message_id=index + 1,
            router_model="m",
        )
    assert len(memory.get(session_id).memory.facts) == 40


async def test_a_damaged_item_does_not_hide_the_rest_of_the_memory(chat_app) -> None:
    app = chat_app()
    session_id = app.repository.create_session().id
    app.repository.save_session_context(
        session_id,
        memory_json='{"facts":[{"text":""},{"text":"Good fact."}],"topics":["Tea"],"decisions":3}',
    )
    memory = app.orchestrator.context_memory.get(session_id).memory
    assert [item.text for item in memory.facts] == ["Good fact."]
    assert memory.topics == ["Tea"]


async def test_one_malformed_change_does_not_discard_the_others(chat_app) -> None:
    app = chat_app()
    app.gateway.memory_json = (
        '{"changes":[{"category":"nonsense","text":"x"},{"category":"facts","text":"Likes tea.",'
        '"topic":"' + "long topic " * 30 + '"}],"memory_worthy":true}'
    )
    events = await app.send("I like drinking tea in the morning")
    session_id = events[0]["data"]["session_id"]
    await app.settle(session_id)
    facts = app.orchestrator.context_memory.get(session_id).memory.facts
    assert [item.text for item in facts] == ["Likes tea."]


async def test_rebuild_waits_out_running_maintenance(chat_app) -> None:
    app = chat_app(context_turns=1, summary_trigger_turns=2)
    session_id = _long_chat(app)
    await app.send("A new question here", session_id)  # maintenance is now queued
    await app.orchestrator.rebuild_context(session_id)
    await asyncio.sleep(0)
    state = app.orchestrator.context_memory.get(session_id)
    assert state.summary == "An earlier part of the conversation."
