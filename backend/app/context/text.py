import re


def truncate_middle(text: str, limit: int) -> str:
    if limit <= 0 or len(text) <= limit:
        return text
    omitted = len(text) - limit
    marker = f"\n…[{omitted} characters omitted]…\n"
    keep = max(0, limit - len(marker))
    head = int(keep * 0.6)
    tail = keep - head
    return f"{text[:head]}{marker}{text[len(text) - tail :] if tail else ''}"


_CODE_BLOCK = re.compile(r"```.*?(?:```|\Z)|`[^`\n]*`", re.DOTALL)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
_QUESTION_START = re.compile(
    r"^\W*(?:(?:and|so|but|ok|okay|now|then)[, ]+)?(?:what|why|how|who|whose|which|where)\b",
    re.IGNORECASE,
)
_POLITE_CHANGE = re.compile(
    r"^\W*(?:can|could|would|will)\s+(?:you|we)\s+(?:please\s+)?"
    r"(?:change|set|use|replace|remember|note|update|switch|move|keep)\b",
    re.IGNORECASE,
)


def user_statements(message: str) -> str:
    kept = []
    for sentence in _SENTENCE_END.split(_CODE_BLOCK.sub(" ", message)):
        sentence = sentence.strip()
        if not sentence:
            continue
        question = sentence.endswith("?") or _QUESTION_START.match(sentence)
        if question and not _POLITE_CHANGE.match(sentence):
            continue
        kept.append(sentence.rstrip("?") if question else sentence)
    return " ".join(kept)
