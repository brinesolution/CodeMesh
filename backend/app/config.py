from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Hard upper bound for prompt size; `Settings.max_prompt_chars` may be set anywhere up to this.
MAX_PROMPT_CHARS_CEILING = 50000


class Settings(BaseSettings):
    """Typed runtime configuration shared by API and services."""

    model_config = SettingsConfigDict(
        env_prefix="CODEMESH_",
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Comma-separated. The API has no login, so only this computer and the CodeMesh page may use it.
    allowed_hosts: str = "127.0.0.1,localhost,[::1]"
    allowed_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    ollama_url: str = "http://127.0.0.1:11434"
    router_model: str = "qwen3:0.6b"
    chat_model: str = "smollm2:1.7b"
    stem_model: str = "qwen3:1.7b"
    code_model: str = "qwen2.5-coder:3b"
    context_turns: int = Field(default=6, ge=1, le=12)
    summary_trigger_turns: int = Field(default=8, ge=2, le=100)
    summary_max_chars: int = Field(default=8000, ge=1000, le=20000)
    memory_max_facts: int = Field(default=24, ge=1, le=100)
    memory_max_decisions: int = Field(default=20, ge=1, le=100)
    memory_max_constraints: int = Field(default=20, ge=1, le=100)
    memory_max_preferences: int = Field(default=16, ge=1, le=100)
    memory_max_open_tasks: int = Field(default=16, ge=1, le=100)
    memory_max_topics: int = Field(default=16, ge=1, le=100)
    database_url: str = "sqlite:///./data/codemesh.db"
    log_level: str = "INFO"
    max_prompt_chars: int = Field(default=12000, ge=1000, le=MAX_PROMPT_CHARS_CEILING)
    # Ollama silently truncates prompts that exceed num_ctx (dropping the *start*, i.e. the system
    # prompt and memory), so the specialist window must cover the assembled context plus the reply.
    specialist_num_ctx: int = Field(default=8192, ge=2048, le=65536)
    structured_num_ctx: int = Field(default=4096, ge=2048, le=32768)
    # Hard cap on generated tokens so a looping small model cannot run until the request timeout.
    max_new_tokens: int = Field(default=4096, ge=256, le=32768)
    # Hidden reasoning of thinking models (such as Qwen3) before a specialist answers. "off" shows
    # the first word almost immediately; "auto" lets the model decide. Measured on qwen3:1.7b with
    # 22 maths and physics questions: 22/22 correct either way, first word 0.1 s against 6-10 s.
    # Router and context calls never think.
    specialist_thinking: Literal["off", "auto"] = "off"
    # Unload the previous specialist before the next one loads. Off, because Ollama already evicts
    # what does not fit, and right after an unload it waits about 5 s for the memory to clear: on an
    # 8 GB GPU a switch took 6.3 s with it and 0.1-1.7 s without while two specialists fit.
    unload_previous_specialist: bool = False
    # While less RAM than this is free, unload idle models: after an answer, and before another
    # specialist loads. 0 turns it off. Ollama keeps past prompts of every loaded model in RAM (up
    # to 8 GB each): 30 turns with three models filled a 16 GB computer, and unloading them freed
    # 8 GB. One turn can use more than 1 GB, so the limit leaves room for that.
    min_free_ram_percent: float = Field(default=15.0, ge=0, le=90)
    # One bounded retry that asks the specialist to fix deterministic validation failures.
    auto_repair_enabled: bool = True
    # Seconds of silence (cold model load, long routing) before the stream emits a heartbeat.
    stream_heartbeat_seconds: float = Field(default=8.0, ge=1, le=60)
    # How long a new request for a busy session waits for the previous one to wind down
    # (for example a Stop immediately followed by Resend) before reporting SESSION_BUSY.
    session_busy_wait_seconds: float = Field(default=3.0, ge=0, le=30)
    max_context_chars: int = Field(default=32000, ge=4000, le=100000)
    ollama_timeout_seconds: float = Field(default=120.0, gt=1, le=900)
    context_analysis_timeout_seconds: float = Field(default=10.0, gt=1, le=60)
    memory_update_timeout_seconds: float = Field(default=12.0, gt=1, le=60)
    summary_update_timeout_seconds: float = Field(default=15.0, gt=1, le=90)
    maintenance_wait_seconds: float = Field(default=1.5, gt=0, le=10)
    route_timeout_seconds: float = Field(default=10.0, gt=1, le=60)
    # Load the router model in the background when the backend starts. The first load from disk took
    # 46 s here, longer than a message may wait, so the first question fell back to the rules.
    warm_router_on_startup: bool = True
    # Measured with qwen3:0.6b: below 0.7 the router was wrong 19 times out of 24, above 0.9 it was
    # right 92% of the time.
    router_confidence_threshold: float = Field(default=0.70, ge=0, le=1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
