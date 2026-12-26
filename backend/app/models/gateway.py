from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ModelInfo:
    name: str
    size_bytes: int | None = None
    digest: str | None = None


@dataclass(frozen=True)
class GenerationResult:
    text: str
    model: str
    total_duration_ns: int | None = None
    load_duration_ns: int | None = None
    prompt_eval_count: int | None = None
    eval_count: int | None = None
    choice_probability: float | None = None


@dataclass(frozen=True)
class GenerationOptions:
    temperature: float | None = None
    num_ctx: int | None = None
    num_predict: int | None = None
    think: bool | None = None


@dataclass(frozen=True)
class StreamChunk:
    text: str = ""
    done: bool = False
    thinking: bool = False
    done_reason: str | None = None
    total_duration_ns: int | None = None
    load_duration_ns: int | None = None
    eval_count: int | None = None


@dataclass(frozen=True)
class RuntimeHealth:
    reachable: bool
    models: tuple[ModelInfo, ...] = ()
    detail: str | None = None

    def has_model(self, name: str) -> bool:
        wanted = name if ":" in name else f"{name}:latest"
        return any(model.name in (name, wanted) for model in self.models)


class ModelGateway(Protocol):
    async def generate(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        structured: bool | dict[str, object] = False,
    ) -> GenerationResult: ...

    def stream(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        options: GenerationOptions | None = None,
    ) -> AsyncIterator[StreamChunk]: ...

    async def list_models(self) -> list[ModelInfo]: ...

    async def health(self) -> RuntimeHealth: ...

    async def unload(self, model: str) -> None: ...

