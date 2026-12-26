"""Small text helpers shared by the context builders."""


def truncate_middle(text: str, limit: int) -> str:
    """Keep the start and end of an oversized message instead of dropping it entirely."""
    if limit <= 0 or len(text) <= limit:
        return text
    omitted = len(text) - limit
    marker = f"\n…[{omitted} characters omitted]…\n"
    keep = max(0, limit - len(marker))
    head = int(keep * 0.6)
    tail = keep - head
    return f"{text[:head]}{marker}{text[len(text) - tail :] if tail else ''}"
