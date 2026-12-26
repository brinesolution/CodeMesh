from collections.abc import Iterable

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_READ_ONLY_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class LocalAccessMiddleware:
    def __init__(self, app: ASGIApp, hosts: Iterable[str], origins: Iterable[str]) -> None:
        self.app = app
        self.hosts = frozenset(host.lower() for host in hosts)
        self.origins = frozenset(origin.lower().rstrip("/") for origin in origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            refusal = self._refusal(scope)
            if refusal is not None:
                await JSONResponse({"detail": refusal}, status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)

    def _refusal(self, scope: Scope) -> str | None:
        headers = Headers(scope=scope)
        host = headers.get("host", "").lower()
        if _without_port(host) not in self.hosts:
            return "This address is not allowed. See CODEMESH_ALLOWED_HOSTS."
        origin = headers.get("origin")
        if origin is None or scope.get("method") in _READ_ONLY_METHODS:
            return None
        if origin.lower() in self.origins or origin.lower() == f"{scope['scheme']}://{host}":
            return None
        return "This website is not allowed to use CodeMesh. See CODEMESH_ALLOWED_ORIGINS."


def _without_port(host: str) -> str:
    if host.startswith("["):
        return host.partition("]")[0] + "]"
    return host.partition(":")[0]
