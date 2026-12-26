"""Ollama keeps past prompts of every loaded model in RAM, so idle models go when RAM runs short."""

import asyncio


def _track(app, free: float) -> list[str]:
    log: list[str] = []
    generate = app.gateway.generate

    async def unload(model: str) -> None:
        log.append(f"unload {model}")
        app.free = 50.0

    async def tracked_generate(**kwargs):
        result = await generate(**kwargs)
        log.append("router call")
        return result

    app.free = free
    app.gateway.unload = unload
    app.gateway.generate = tracked_generate
    app.orchestrator.lifecycle._free_ram = lambda: app.free  # noqa: SLF001
    return log


async def _released(app) -> None:
    task = app.orchestrator._memory_release  # noqa: SLF001
    assert task is not None
    await asyncio.wait_for(task, 5)


async def test_low_ram_unloads_the_idle_specialist_after_the_memory_work(chat_app) -> None:
    app = chat_app(min_free_ram_percent=12)
    log = _track(app, free=50.0)
    session_id = app.repository.create_session().id
    await app.send("My favourite colour is teal.", session_id, mode="conversation")
    await _released(app)
    assert not any(entry.startswith("unload") for entry in log)

    app.free = 3.0
    await app.send("We decided to use PostgreSQL for the app.", session_id, mode="coding")
    await _released(app)

    assert log[-1] == f"unload {app.models.get_model('conversation').model}"
    assert log.count(log[-1]) == 1
    assert "router call" in log


async def test_nothing_is_unloaded_while_another_chat_is_answering(chat_app) -> None:
    app = chat_app(min_free_ram_percent=12)
    log = _track(app, free=3.0)
    first = app.repository.create_session().id
    second = app.repository.create_session().id
    answering = app.orchestrator.stream_chat(
        message="Tell me about rivers", mode="stem", session_id=second
    )
    await anext(answering)

    await app.send("Hello there friend", first, mode="conversation")
    await _released(app)
    assert not any(entry.startswith("unload") for entry in log)

    async for _ in answering:
        pass
    await _released(app)
    assert any(entry.startswith("unload") for entry in log)
