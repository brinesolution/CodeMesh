"""Helpers for the NDJSON chat stream."""

import asyncio
from collections.abc import AsyncIterator

_DONE = object()


async def with_heartbeat(
    source: AsyncIterator[dict[str, object]], interval_seconds: float
) -> AsyncIterator[dict[str, object]]:
    """Pass ``source`` events through, emitting ``{"type": "heartbeat"}`` after each quiet interval.

    Cold model loads and slow routing can leave the stream silent for many seconds. A periodic
    heartbeat keeps proxies and browsers from treating the connection as dead and lets the UI show
    that the backend is alive. Closing this generator (client disconnect) cancels the pending read
    and closes the source, so cancellation still reaches the orchestrator.
    """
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
