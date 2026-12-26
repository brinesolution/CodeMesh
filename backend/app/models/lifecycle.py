import asyncio
import logging
import time
from collections.abc import Callable

from app.models.gateway import ModelGateway

logger = logging.getLogger(__name__)


class ModelLifecycle:
    """Keep the router and at most one specialist intentionally resident."""

    def __init__(
        self, gateway: ModelGateway, protected_models: Callable[[], set[str]] | None = None
    ) -> None:
        self.gateway = gateway
        # Models that must stay resident (the router); never unload them as a "previous specialist".
        self._protected_models = protected_models or (lambda: set())
        self._active_specialist: str | None = None
        self._lock = asyncio.Lock()

    @property
    def active_specialist(self) -> str | None:
        return self._active_specialist

    async def prepare_specialist(self, model: str) -> float:
        async with self._lock:
            is_switch = self._active_specialist is not None and self._active_specialist != model
            started = time.perf_counter()
            if is_switch and self._active_specialist in self._protected_models():
                is_switch = False
            previous = self._active_specialist
            if is_switch and previous is not None:
                try:
                    await self.gateway.unload(previous)
                except Exception as exc:  # lifecycle cleanup must not break a request
                    logger.warning("model_unload_failed model=%s error=%s", previous, exc)
            self._active_specialist = model
            return round((time.perf_counter() - started) * 1000, 2) if is_switch else 0.0
