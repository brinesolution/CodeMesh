import asyncio
import logging
from collections.abc import Callable

from app.models.gateway import ModelGateway
from app.telemetry.system import free_ram_percent

logger = logging.getLogger(__name__)

# How long Windows may take to hand back the memory of a model that was just unloaded.
RELEASE_WAIT_SECONDS = 3.0
RELEASE_POLL_SECONDS = 0.25


class ModelLifecycle:
    """Tracks which specialist answers, and unloads models when that is asked for or needed."""

    def __init__(
        self,
        gateway: ModelGateway,
        protected_models: Callable[[], set[str]] | None = None,
        *,
        unload_previous: bool = False,
        min_free_ram_percent: float = 0.0,
        free_ram: Callable[[], float] = free_ram_percent,
    ) -> None:
        self.gateway = gateway
        # Models that must stay resident (the router); never unload them as a "previous specialist".
        self._protected_models = protected_models or (lambda: set())
        self._unload_previous = unload_previous
        self._min_free_ram_percent = min_free_ram_percent
        self._free_ram = free_ram
        self._active_specialist: str | None = None
        self._used_specialists: set[str] = set()
        self._releasing = False
        self._lock = asyncio.Lock()

    @property
    def active_specialist(self) -> str | None:
        return self._active_specialist

    async def prepare_specialist(self, model: str) -> None:
        async with self._lock:
            previous, self._active_specialist = self._active_specialist, model
            idle = self._used_specialists - self._protected_models() - {model}
            self._used_specialists.add(model)
            if not self._is_short():  # else make room before another model loads
                idle &= {previous} if self._unload_previous else set()
            for other in sorted(idle):
                if await self._unload(other):
                    self._used_specialists.discard(other)

    async def release_memory(self, busy: Callable[[], bool] = lambda: False) -> list[str]:
        """Unload idle models while the computer is short of RAM; returns what was unloaded.

        A loaded model keeps a copy of past prompts in RAM, up to 8 GB for each model, for as long
        as it stays loaded. The model that will be missed least goes first, and the work stops as
        soon as there is enough free RAM or somebody sends a message.
        """
        if self._releasing or not self._is_short():
            return []
        self._releasing = True
        released: list[str] = []
        try:
            routers = self._protected_models()
            current = {self._active_specialist} if self._active_specialist else set()
            others = self._used_specialists - routers - current
            for model in [*sorted(others), *sorted(routers - current), *sorted(current)]:
                if busy() or not self._is_short():
                    break
                if not await self._unload(model):
                    continue
                released.append(model)
                self._used_specialists.discard(model)
                await self._wait_for_memory()
        finally:
            self._releasing = False
        if released:
            logger.info(
                "models_released_for_memory models=%s free_ram_percent=%.0f",
                ",".join(released),
                self._free_ram(),
            )
        return released

    def _is_short(self) -> bool:
        return self._free_ram() < self._min_free_ram_percent

    async def _wait_for_memory(self) -> None:
        for _ in range(round(RELEASE_WAIT_SECONDS / RELEASE_POLL_SECONDS)):
            if not self._is_short():
                return
            await asyncio.sleep(RELEASE_POLL_SECONDS)

    async def _unload(self, model: str) -> bool:
        try:
            await self.gateway.unload(model)
        except Exception as exc:  # lifecycle cleanup must not break a request
            logger.warning("model_unload_failed model=%s error=%s", model, exc)
            return False
        return True
