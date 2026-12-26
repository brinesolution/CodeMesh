"""How much of a model's window a text needs, without loading a tokenizer.

Ollama drops the *start* of a prompt that does not fit (the instructions and the memory) without
saying so, so the size has to be known beforehand. Measured on the default models: English prose
has about 5.8 characters per token and source code 4.3, but every digit is a token of its own and
other scripts need one to two tokens per character. The weights below err on the high side.
"""

import re
from collections.abc import Iterable

from app.context.text import truncate_middle

MESSAGE_OVERHEAD = 8  # role markers around each chat message
_DIGIT = re.compile(r"[0-9]")
_PUNCTUATION = re.compile(r"[!-/:-@\[-`{-~]")
_NON_ASCII = re.compile(r"[^\x00-\x7f]")


def estimate_tokens(text: str) -> int:
    digits = len(_DIGIT.findall(text))
    punctuation = len(_PUNCTUATION.findall(text))
    other = len(_NON_ASCII.findall(text))
    plain = len(text) - digits - punctuation - other
    return int(plain / 4.5 + digits * 1.2 + punctuation * 0.7 + other * 1.7) + 1


def estimate_messages(messages: Iterable[dict[str, str]]) -> int:
    return sum(estimate_tokens(item["content"]) + MESSAGE_OVERHEAD for item in messages)


def fit_tokens(text: str, limit: int) -> str:
    """``text`` shortened in the middle until it needs at most about ``limit`` tokens."""
    size = len(text)
    fitted = text
    while size > 200 and (needed := estimate_tokens(fitted)) > limit:
        size = max(200, int(size * limit / needed * 0.95))
        fitted = truncate_middle(text, size)
    return fitted
