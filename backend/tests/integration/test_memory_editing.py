"""The user can add, correct and delete what a chat remembers."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.context.schemas import MemoryChange, MemoryUpdate
from app.main import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'memory.db'}"))
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def session(client) -> str:
    session_id = client.post("/api/v1/sessions", json={}).json()["id"]
    client.app.state.context_memory.apply_memory_update(
        session_id,
        MemoryUpdate(
            changes=[
                MemoryChange(
                    category="decisions", key="project.database", text="Database = Redis."
                ),
                MemoryChange(category="topics", text="Weather App"),
            ]
        ),
        source_message_id=1,
        router_model="m",
    )
    return session_id


def _decisions(view: dict) -> list[dict]:
    return view["memory"]["decisions"]


def test_a_note_can_be_corrected_and_is_still_replaced_by_later_decisions(client, session) -> None:
    base = f"/api/v1/sessions/{session}/context"
    item = _decisions(client.get(base).json())[0]

    view = client.patch(f"{base}/memory/{item['id']}", json={"text": "  Database = MySQL. "})

    assert view.status_code == 200
    assert _decisions(view.json())[0]["text"] == "Database = MySQL."
    client.app.state.context_memory.apply_memory_update(
        session,
        MemoryUpdate(changes=[], memory_worthy=False),
        source_message_id=2,
        router_model="m",
        source_text="Change the database to PostgreSQL.",
    )
    assert [d["text"] for d in _decisions(client.get(base).json())] == ["Database = PostgreSQL."]


def test_a_note_can_be_deleted_and_the_change_is_recorded(client, session) -> None:
    base = f"/api/v1/sessions/{session}/context"
    item = _decisions(client.get(base).json())[0]

    assert _decisions(client.delete(f"{base}/memory/{item['id']}").json()) == []
    assert client.delete(f"{base}/memory/{item['id']}").status_code == 404
    event = client.app.state.repository.list_memory_events(session)[-1]
    assert (event.event_type, event.old_value) == ("removed", "Database = Redis.")


def test_a_note_can_be_added_once(client, session) -> None:
    base = f"/api/v1/sessions/{session}/context"
    note = {"category": "preferences", "text": "Answer in Spanish"}

    added = client.post(f"{base}/memory", json=note)

    assert added.status_code == 201
    assert added.json()["memory"]["preferences"][0]["text"] == "Answer in Spanish"
    assert client.post(f"{base}/memory", json=note).status_code == 409
    assert client.post(f"{base}/memory", json={**note, "category": "x"}).status_code == 422
    assert client.post(f"{base}/memory", json={**note, "text": "   "}).status_code == 422


def test_the_goal_and_topics_can_be_changed(client, session) -> None:
    base = f"/api/v1/sessions/{session}/context"

    goal = client.put(f"{base}/goal", json={"goal": "Ship it"}).json()
    assert goal["memory"]["current_goal"] == "Ship it"
    assert client.put(f"{base}/goal", json={"goal": None}).json()["memory"]["current_goal"] is None
    topics = client.delete(f"{base}/topics", params={"name": "Weather App"}).json()
    assert topics["memory"]["topics"] == []


def test_unknown_chats_and_running_rebuilds_are_refused(client, session) -> None:
    assert client.delete("/api/v1/sessions/nope/context/memory/1").status_code == 404
    client.app.state.orchestrator._rebuilding.add(session)  # noqa: SLF001
    response = client.put(f"/api/v1/sessions/{session}/context/goal", json={"goal": "Ship it"})
    assert response.status_code == 409
