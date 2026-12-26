from dataclasses import dataclass


@dataclass(frozen=True)
class ExpertDefinition:
    key: str
    display_name: str
    model_key: str
    system_prompt: str
    context_char_limit: int
    validator: str | None = None
    # Lower for precision-sensitive experts (code, math); higher for open conversation.
    temperature: float = 0.55

