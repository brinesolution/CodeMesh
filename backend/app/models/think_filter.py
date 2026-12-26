_OPEN = "<think>"
_CLOSE = "</think>"


def _partial_suffix(text: str, tag: str) -> int:
    lowered = text.lower()
    for size in range(min(len(tag) - 1, len(lowered)), 0, -1):
        if tag.startswith(lowered[-size:]):
            return size
    return 0


class ThinkFilter:
    def __init__(self) -> None:
        self._buffer = ""
        self._inside = False
        self._strip_leading = False

    def feed(self, text: str) -> str:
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
        tail = "" if self._inside else self._emit(self._buffer)
        self._buffer = ""
        self._inside = False
        return tail
