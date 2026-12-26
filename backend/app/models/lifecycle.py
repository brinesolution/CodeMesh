import asyncio
import logging
from collections.abc import Callable

from app.models.gateway import ModelGateway

logger = logging.getLogger(__name__)


class ModelLifecycle:
    """Tracks which specialist answers, and optionally unloads the one before it."""

    def __init__(
        self,
        gateway: ModelGateway,
        protected_models: Callable[[], set[str]] | None = None,
        *,
        unload_previous: bool = False,
    ) -> None:
        self.gateway = gateway
        # Models that must stay resident (the router); never unload them as a "previous specialist".
        self._protected_models = protected_models or (lambda: set())
        self._unload_previous = unload_previous
        self._active_specialist: str | None = None
        self._lock = asyncio.Lock()

    @property
    def active_specialist(self) -> str | None:
        return self._active_specialist

    async def prepare_specialist(self, model: str) -> None:
        async with self._lock:
            previous, self._active_specialist = self._active_specialist, model
            if (
                not self._unload_previous
                or previous is None
                or previous == model
                or previous in self._protected_models()
            ):
                return
            try:
                await self.gateway.unload(previous)
            except Exception as exc:  # lifecycle cleanup must not break a request
                logger.warning("model_unload_failed model=%s error=%s", previous, exc)
