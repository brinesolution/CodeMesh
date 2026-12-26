import re
from collections.abc import Iterable

from app.context.text import truncate_middle

MESSAGE_OVERHEAD = 8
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
    size = len(text)
    fitted = text
    while size > 200 and (needed := estimate_tokens(fitted)) > limit:
        size = max(200, int(size * limit / needed * 0.95))
        fitted = truncate_middle(text, size)
    return fitted
