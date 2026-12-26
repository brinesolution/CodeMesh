from fastapi.testclient import TestClient

from app.main import create_app


def test_health_endpoint_reports_backend_up() -> None:
    client = TestClient(create_app())

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["backend"] == "up"
    assert payload["database"] == "up"


def test_health_endpoint_reports_database_failure_and_recovers(monkeypatch) -> None:
    client = TestClient(create_app())
    app = client.app
    probes = iter([False, True])
    monkeypatch.setattr(
        app.state.repository, "check_database", lambda: next(probes), raising=False
    )

    unavailable = client.get("/api/v1/health")
    recovered = client.get("/api/v1/health")

    assert unavailable.status_code == 503
    assert unavailable.json()["status"] == "unavailable"
    assert unavailable.json()["database"] == "down"
    assert recovered.status_code == 200
    assert recovered.json()["database"] == "up"

