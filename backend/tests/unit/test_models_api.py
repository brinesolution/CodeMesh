import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models.assignments import ModelAssignments
from app.models.gateway import GenerationResult, ModelInfo, RuntimeHealth, StreamChunk
from app.persistence.repository import ChatRepository


class CatalogGateway:
    async def health(self) -> RuntimeHealth:
        return RuntimeHealth(
            True,
            (
                ModelInfo("qwen3:0.6b", size_bytes=600),
                ModelInfo("smollm2:1.7b", size_bytes=1700),
                ModelInfo("qwen3:1.7b", size_bytes=1700),
                ModelInfo("qwen2.5-coder:3b", size_bytes=3000),
                ModelInfo("phi4-mini", size_bytes=4000),
            ),
        )

    async def generate(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        structured: bool = False,
    ) -> GenerationResult:
        return GenerationResult("{}", model)

    async def stream(self, *, model: str, messages: list[dict[str, str]], **_options):
        yield StreamChunk(done=True)

    async def unload(self, model: str) -> None:
        return None


def test_models_endpoint_discovers_and_assigns_installed_models(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'models.db'}")
    app = create_app(settings)
    app.state.gateway = CatalogGateway()

    with TestClient(app) as client:
        initial = client.get("/api/v1/models")
        assert initial.status_code == 200
        initial_payload = initial.json()
        assert {model["name"] for model in initial_payload["available_models"]} >= {"phi4-mini"}
        assert initial_payload["assignments"]["coding"] == "qwen2.5-coder:3b"

        assigned = client.put("/api/v1/models/coding", json={"model": "phi4-mini"})
        assert assigned.status_code == 200
        assert assigned.json()["assignments"]["coding"] == "phi4-mini"

        rejected = client.put("/api/v1/models/coding", json={"model": "missing:9b"})
        assert rejected.status_code == 400

        restored = client.post("/api/v1/models/reset")
        assert restored.status_code == 200
        assert restored.json()["assignments"]["coding"] == "qwen2.5-coder:3b"


def _client(settings: Settings) -> TestClient:
    app = create_app(settings)
    app.state.gateway = CatalogGateway()
    return TestClient(app)


def test_a_chosen_model_is_still_chosen_after_a_restart(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'models.db'}")
    with _client(settings) as client:
        client.put("/api/v1/models/coding", json={"model": "phi4-mini"})

    with _client(settings) as client:
        payload = client.get("/api/v1/models").json()
        assert payload["assignments"]["coding"] == "phi4-mini"
        assert payload["defaults"]["coding"] == "qwen2.5-coder:3b"
        client.post("/api/v1/models/reset")

    with _client(settings) as client:
        assignments = client.get("/api/v1/models").json()["assignments"]
        assert assignments["coding"] == "qwen2.5-coder:3b"


def test_only_changed_roles_are_stored_so_the_configuration_still_rules_the_rest(tmp_path) -> None:
    database_url = f"sqlite:///{tmp_path / 'models.db'}"
    with _client(Settings(database_url=database_url)) as client:
        client.put("/api/v1/models/coding", json={"model": "phi4-mini"})
        client.put("/api/v1/models/stem", json={"model": "phi4-mini"})
        client.put("/api/v1/models/stem", json={"model": "qwen3:1.7b"})

    changed = Settings(database_url=database_url, chat_model="phi4-mini", stem_model="phi4-mini")
    with _client(changed) as client:
        assert client.get("/api/v1/models").json()["assignments"] == {
            "router": "qwen3:0.6b",
            "conversation": "phi4-mini",
            "stem": "phi4-mini",
            "coding": "phi4-mini",
        }


@pytest.mark.parametrize(
    "stored", ["not json", "[]", '{"coding": 7, "poet": "phi4-mini", "stem": " "}']
)
def test_unreadable_saved_choices_fall_back_to_the_defaults(tmp_path, stored) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'models.db'}")
    ChatRepository(settings).save_application_setting(ModelAssignments.SETTING_KEY, stored)

    with _client(settings) as client:
        payload = client.get("/api/v1/models").json()

    assert payload["assignments"] == payload["defaults"]


def test_an_untagged_model_name_counts_as_installed() -> None:
    health = RuntimeHealth(True, (ModelInfo("phi4-mini:latest"), ModelInfo("qwen3:1.7b")))

    assert health.has_model("phi4-mini")
    assert health.has_model("phi4-mini:latest")
    assert not health.has_model("qwen3")
