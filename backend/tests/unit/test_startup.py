import asyncio
import threading

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.errors import OllamaUnavailable
from app.main import create_app


class SlowRouter:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.models: list[str] = []
        self.started = threading.Event()
        self.cancelled = False

    async def generate(self, *, model, messages, structured=False):
        self.models.append(model)
        self.started.set()
        if self.error:
            raise self.error
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            self.cancelled = True
            raise


def _app(tmp_path, gateway: SlowRouter, **overrides):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'startup.db'}", **overrides))
    app.state.router_service.gateway = gateway
    return app


def test_the_router_loads_in_the_background_and_does_not_hold_up_the_app(tmp_path) -> None:
    router = SlowRouter()

    with TestClient(_app(tmp_path, router, warm_router_on_startup=True)) as client:
        assert router.started.wait(5)
        assert client.get("/api/v1/sessions").status_code == 200

    assert router.models == ["qwen3:0.6b"]
    assert router.cancelled


@pytest.mark.parametrize("error", [OllamaUnavailable("not running"), RuntimeError("bad reply")])
def test_the_app_starts_when_the_router_cannot_load(tmp_path, error) -> None:
    router = SlowRouter(error)

    with TestClient(_app(tmp_path, router, warm_router_on_startup=True)) as client:
        assert router.started.wait(5)
        assert client.get("/api/v1/sessions").status_code == 200


def test_the_warm_up_can_be_switched_off(tmp_path) -> None:
    router = SlowRouter()

    with TestClient(_app(tmp_path, router, warm_router_on_startup=False)) as client:
        client.get("/api/v1/sessions")

    assert router.models == []
