import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

LOCAL = "http://127.0.0.1:8000"


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'access.db'}",
        allowed_hosts="127.0.0.1, localhost, [::1]",
    )
    with TestClient(create_app(settings), base_url=LOCAL) as test_client:
        yield test_client


@pytest.mark.parametrize(
    "host",
    ["evil.example", "evil.example:8000", "127.0.0.1.evil.example", "localhost.evil.example", ""],
)
def test_a_foreign_host_name_cannot_read_chats(client, host) -> None:
    client.post("/api/v1/sessions", json={"title": "Private plan"})

    response = client.get("/api/v1/sessions", headers={"Host": host})

    assert response.status_code == 403
    assert "Private plan" not in response.text


@pytest.mark.parametrize("host", ["127.0.0.1:8000", "LOCALHOST:8000", "localhost", "[::1]:8000"])
def test_local_names_work(client, host) -> None:
    assert client.get("/api/v1/sessions", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://127.0.0.1:3000"])
def test_another_website_cannot_change_anything(client, origin) -> None:
    session = client.post("/api/v1/sessions", json={}).json()

    # A plain-text POST and a DELETE without a body: the first needs no preflight at all.
    created = client.post(
        "/api/v1/sessions", content="{}", headers={"Origin": origin, "Content-Type": "text/plain"}
    )
    reset = client.post("/api/v1/models/reset", headers={"Origin": origin})
    deleted = client.delete(f"/api/v1/sessions/{session['id']}", headers={"Origin": origin})

    assert (created.status_code, reset.status_code, deleted.status_code) == (403, 403, 403)
    assert len(client.get("/api/v1/sessions").json()) == 1


@pytest.mark.parametrize("origin", [None, "http://localhost:5173", "http://127.0.0.1:5173", LOCAL])
def test_the_app_its_api_page_and_local_programs_can_make_changes(client, origin) -> None:
    headers = {"Origin": origin} if origin else {}

    assert client.post("/api/v1/sessions", json={}, headers=headers).status_code == 200


def test_only_the_app_gets_cors_permission(client) -> None:
    preflight = {"Access-Control-Request-Method": "DELETE"}

    allowed = client.options(
        "/api/v1/sessions/x", headers={"Origin": "http://localhost:5173", **preflight}
    )
    refused = client.options(
        "/api/v1/sessions/x", headers={"Origin": "https://evil.example", **preflight}
    )

    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-origin" not in refused.headers
