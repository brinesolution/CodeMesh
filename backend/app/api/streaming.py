import asyncio
from collections.abc import AsyncIterator

_DONE = object()


async def with_heartbeat(
    source: AsyncIterator[dict[str, object]], interval_seconds: float
) -> AsyncIterator[dict[str, object]]:
    iterator = source.__aiter__()

    async def next_event() -> object:
        try:
            return await iterator.__anext__()
        except StopAsyncIteration:
            return _DONE

    pending: asyncio.Task[object] = asyncio.ensure_future(next_event())
    try:
        while True:
            done, _ = await asyncio.wait({pending}, timeout=interval_seconds)
            if not done:
                yield {"type": "heartbeat", "data": {}}
                continue
            event = pending.result()
            if event is _DONE:
                return
            yield event  # type: ignore[misc]
            pending = asyncio.ensure_future(next_event())
    finally:
        if not pending.done():
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
        aclose = getattr(iterator, "aclose", None)
        if aclose is not None:
            await aclose()
