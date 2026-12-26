"""Remove ``<think>...</think>`` reasoning spans from a streamed model response.

Some local reasoning models (for example qwen3) emit their private reasoning inline. It must not
reach the UI, be persisted, or be fed back into later context, so specialists' streams pass
through this filter. Tags may be split across chunks.
"""

_OPEN = "<think>"
_CLOSE = "</think>"


def _partial_suffix(text: str, tag: str) -> int:
    """Length of the longest suffix of ``text`` that is a proper prefix of ``tag``."""
    lowered = text.lower()
    for size in range(min(len(tag) - 1, len(lowered)), 0, -1):
        if tag.startswith(lowered[-size:]):
            return size
    return 0


class ThinkFilter:
    def __init__(self) -> None:
        self._buffer = ""
        self._inside = False
        self._strip_leading = False  # drop blank lines that follow a closed reasoning span

    def feed(self, text: str) -> str:
        """Return the visible portion of ``text`` (possibly empty)."""
        self._buffer += text
        visible: list[str] = []
        while True:
            lowered = self._buffer.lower()
            if self._inside:
                end = lowered.find(_CLOSE)
                if end == -1:
                    keep = _partial_suffix(self._buffer, _CLOSE)
                    self._buffer = self._buffer[len(self._buffer) - keep :] if keep else ""
                    break
                self._buffer = self._buffer[end + len(_CLOSE) :]
                self._inside = False
                self._strip_leading = True
                continue
            start = lowered.find(_OPEN)
            if start == -1:
                hold = _partial_suffix(self._buffer, _OPEN)
                cut = len(self._buffer) - hold
                visible.append(self._emit(self._buffer[:cut]))
                self._buffer = self._buffer[cut:]
                break
            visible.append(self._emit(self._buffer[:start]))
            self._buffer = self._buffer[start + len(_OPEN) :]
            self._inside = True
        return "".join(visible)

    def _emit(self, text: str) -> str:
        if self._strip_leading:
            text = text.lstrip()
            if text:
                self._strip_leading = False
        return text

    def flush(self) -> str:
        """Return held-back text at end of stream (an unterminated reasoning span is dropped)."""
        tail = "" if self._inside else self._emit(self._buffer)
        self._buffer = ""
        self._inside = False
        return tail
