import json
import math
from collections.abc import AsyncIterator

import httpx

from app.config import Settings
from app.core.errors import (
    CodeMeshError,
    GenerationFailed,
    GenerationTimeout,
    ModelNotInstalled,
    OllamaUnavailable,
)
from app.models.gateway import (
    GenerationOptions,
    GenerationResult,
    ModelGateway,
    ModelInfo,
    RuntimeHealth,
    StreamChunk,
)


def _runtime_error(detail: str, status_code: int | None = None) -> CodeMeshError:
    """Translate an error reported by Ollama itself (it is reachable, so never "not running")."""
    lowered = detail.lower()
    if status_code == 404 or ("model" in lowered and "not found" in lowered):
        return ModelNotInstalled("The requested Ollama model is not installed.")
    if "memory" in lowered:
        return GenerationFailed(
            "There is not enough free memory for this model. Close other apps or pick a smaller "
            "model."
        )
    shown = " ".join(detail.split())[:200] or f"HTTP {status_code}"
    return GenerationFailed(f"The local model stopped with an error: {shown}")


def _error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text
    return str(payload.get("error", "")) if isinstance(payload, dict) else response.text


class OllamaClient(ModelGateway):
    def __init__(
        self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.base_url = settings.ollama_url.rstrip("/")
        self.timeout = httpx.Timeout(settings.ollama_timeout_seconds, connect=5.0)
        self.settings = settings
        self._transport = transport
        # Models whose runtime rejected the `think` switch; it is not sent to them again.
        self._no_think_switch: set[str] = set()

    def _client(self, timeout: httpx.Timeout | float) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url, timeout=timeout, transport=self._transport
        )

    def _with_think(self, body: dict[str, object], think: bool | None) -> dict[str, object]:
        if think is None or body["model"] in self._no_think_switch:
            return body
        return {**body, "think": think}

    def _rejected_think(self, body: dict[str, object], response: httpx.Response) -> bool:
        """True (and remembered) when the only problem is a runtime that lacks the switch."""
        if (
            "think" in body
            and response.status_code == 400
            and "think" in _error_detail(response).lower()
        ):
            self._no_think_switch.add(str(body["model"]))
            return True
        return False

    async def health(self) -> RuntimeHealth:
        try:
            async with self._client(5.0) as client:
                response = await client.get("/api/tags")
                response.raise_for_status()
                payload = response.json()
            models = tuple(
                ModelInfo(
                    name=item.get("name", ""),
                    size_bytes=item.get("size"),
                    digest=item.get("digest"),
                )
                for item in payload.get("models", [])
                if item.get("name")
            )
            return RuntimeHealth(True, models)
        except (httpx.HTTPError, OSError) as exc:
            return RuntimeHealth(False, detail=str(exc))

    async def list_models(self) -> list[ModelInfo]:
        result = await self.health()
        if not result.reachable:
            raise OllamaUnavailable(result.detail or "Ollama is not reachable.")
        return list(result.models)

    async def generate(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        structured: bool | dict[str, object] = False,
    ) -> GenerationResult:
        """One complete reply; ``structured`` asks for JSON, optionally matching a JSON schema."""
        body: dict[str, object] = {
            "model": model,
            "messages": messages,
            "stream": False,
            # Structured calls are the router/context-intelligence calls: keep that model warm
            # longer. (Keyed on the call type, not a hard-coded model name, because the router
            # model is runtime-configurable.)
            "keep_alive": "10m" if structured else "5m",
            "options": {
                "temperature": 0.15 if structured else 0.55,
                "num_ctx": self.settings.structured_num_ctx
                if structured
                else self.settings.specialist_num_ctx,
                "num_predict": 1024 if structured else self.settings.max_new_tokens,
            },
        }
        if structured:
            body["format"] = "json" if structured is True else structured
            choice = _choice_field(structured)
            if choice is not None:
                body["logprobs"] = True
                body["top_logprobs"] = 8
            # Hidden reasoning made one routing call take 33 s instead of 0.8 s, and the JSON
            # format leaves no room for it anyway.
            body = self._with_think(body, False)
        try:
            async with self._client(self.timeout) as client:
                response = await client.post("/api/chat", json=body)
                if self._rejected_think(body, response):
                    body.pop("think")
                    response = await client.post("/api/chat", json=body)
                response.raise_for_status()
                payload = response.json()
            if payload.get("error"):
                raise _runtime_error(str(payload["error"]))
            message = payload.get("message", {})
            return GenerationResult(
                text=str(message.get("content", "")),
                model=model,
                total_duration_ns=payload.get("total_duration"),
                load_duration_ns=payload.get("load_duration"),
                prompt_eval_count=payload.get("prompt_eval_count"),
                eval_count=payload.get("eval_count"),
                choice_probability=_choice_probability(
                    payload.get("logprobs"), _choice_field(structured)
                ),
            )
        except httpx.TimeoutException as exc:
            raise GenerationTimeout("Ollama generation timed out.") from exc
        except httpx.HTTPStatusError as exc:
            raise _runtime_error(_error_detail(exc.response), exc.response.status_code) from exc
        except httpx.RequestError as exc:
            raise OllamaUnavailable("Local Ollama is not reachable.") from exc
        except ValueError as exc:
            raise GenerationFailed("The local model returned an unreadable response.") from exc

    async def stream(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        options: GenerationOptions | None = None,
    ) -> AsyncIterator[StreamChunk]:
        """Yield the answer as it is written.

        Ends normally only after Ollama confirmed the answer is complete. An error line or a
        connection that closes early raises, so a cut-off answer can never pass as a finished one.
        """
        requested = options or GenerationOptions()
        body: dict[str, object] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "keep_alive": "5m",
            "options": {
                "temperature": requested.temperature if requested.temperature is not None else 0.55,
                "num_ctx": requested.num_ctx or self.settings.specialist_num_ctx,
                "num_predict": requested.num_predict or self.settings.max_new_tokens,
            },
        }
        body = self._with_think(body, requested.think)
        try:
            async with self._client(self.timeout) as client:
                for _ in range(2):
                    async with client.stream("POST", "/api/chat", json=body) as response:
                        if response.status_code >= 400:
                            await response.aread()
                            if self._rejected_think(body, response):
                                body.pop("think")
                                continue
                            response.raise_for_status()
                        async for line in response.aiter_lines():
                            if not line.strip():
                                continue
                            chunk = _stream_chunk(line)
                            yield chunk
                            if chunk.done:
                                return
                        raise GenerationFailed(
                            "The local model stopped before the answer was finished."
                        )
        except httpx.TimeoutException as exc:
            raise GenerationTimeout("Ollama streaming timed out.") from exc
        except httpx.HTTPStatusError as exc:
            raise _runtime_error(_error_detail(exc.response), exc.response.status_code) from exc
        except httpx.RequestError as exc:
            raise OllamaUnavailable("Local Ollama is not reachable.") from exc

    async def unload(self, model: str) -> None:
        try:
            async with self._client(10.0) as client:
                response = await client.post(
                    "/api/generate", json={"model": model, "keep_alive": 0}
                )
                response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise _runtime_error(_error_detail(exc.response), exc.response.status_code) from exc
        except httpx.RequestError as exc:
            raise OllamaUnavailable("Local Ollama is not reachable.") from exc


def _stream_chunk(line: str) -> StreamChunk:
    try:
        payload = json.loads(line)
    except ValueError as exc:
        raise GenerationFailed("The local model returned an unreadable response.") from exc
    if payload.get("error"):
        raise _runtime_error(str(payload["error"]))
    message = payload.get("message") or {}
    return StreamChunk(
        text=str(message.get("content") or ""),
        done=bool(payload.get("done", False)),
        thinking=bool(message.get("thinking")),
        done_reason=payload.get("done_reason"),
        total_duration_ns=payload.get("total_duration"),
        load_duration_ns=payload.get("load_duration"),
        eval_count=payload.get("eval_count"),
    )


def _choice_field(schema: bool | dict[str, object]) -> tuple[str, tuple[str, ...]] | None:
    """The first property of a JSON schema that is a pick from a fixed list of words."""
    properties = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(properties, dict):
        return None
    for name, rule in properties.items():
        if isinstance(rule, dict) and isinstance(rule.get("enum"), list):
            return str(name), tuple(str(option).lower() for option in rule["enum"])
    return None


def _choice_probability(
    logprobs: object, choice: tuple[str, tuple[str, ...]] | None
) -> float | None:
    """The share of probability the model gave to the option it picked.

    A small model's own "confidence" number is close to random. The probability of the word it
    chose is not, so callers can tell a sure answer from a coin toss. ``None`` when the runtime
    does not report token probabilities (older Ollama versions).
    """
    if choice is None or not isinstance(logprobs, list):
        return None
    field, options = choice
    written = ""
    for token in logprobs:
        if not isinstance(token, dict):
            return None
        text = str(token.get("token", ""))
        word = text.strip(' ":\n').lower()
        if word and f'"{field}"' in written:
            shares = dict.fromkeys(options, 0.0)
            for candidate in token.get("top_logprobs") or [token]:
                start = str(candidate.get("token", "")).strip(' ":\n').lower()
                for option in options:
                    if start and option.startswith(start):
                        shares[option] += math.exp(float(candidate.get("logprob", -100.0)))
                        break
            picked = next((option for option in options if option.startswith(word)), None)
            total = sum(shares.values())
            return shares[picked] / total if picked is not None and total > 0 else None
        written += text
    return None
