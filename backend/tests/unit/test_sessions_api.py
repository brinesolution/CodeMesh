from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_session_history_returns_newest_page_then_older_page_without_leaks(tmp_path) -> None:
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'sessions.db'}"))
    repository = app.state.repository
    session = repository.create_session()
    other = repository.create_session()
    for index in range(8):
        repository.add_message(session.id, role="user", content=f"message-{index}")
        repository.add_message(other.id, role="user", content=f"other-{index}")

    with TestClient(app) as client:
        first = client.get(f"/api/v1/sessions/{session.id}?limit=3").json()
        older = client.get(
            f"/api/v1/sessions/{session.id}?limit=3"
            f"&before_created_at={first['next_before_created_at']}"
            f"&before_id={first['next_before_id']}"
        ).json()

    assert [message["content"] for message in first["messages"]] == [
        "message-5",
        "message-6",
        "message-7",
    ]
    assert first["has_more"] is True
    assert first["next_before_id"] == first["messages"][0]["id"]
    assert first["next_before_created_at"] == first["messages"][0]["created_at"]
    assert [message["content"] for message in older["messages"]] == [
        "message-2",
        "message-3",
        "message-4",
    ]
    assert older["has_more"] is True
    assert all(not message["content"].startswith("other") for message in first["messages"])


def test_session_history_handles_empty_and_rejects_invalid_limits(tmp_path) -> None:
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'empty-sessions.db'}"))
    session = app.state.repository.create_session()

    with TestClient(app) as client:
        empty = client.get(f"/api/v1/sessions/{session.id}")
        too_small = client.get(f"/api/v1/sessions/{session.id}?limit=0")
        too_large = client.get(f"/api/v1/sessions/{session.id}?limit=201")

    assert empty.status_code == 200
    assert empty.json()["messages"] == []
    assert empty.json()["has_more"] is False
    assert empty.json()["next_before_id"] is None
    assert empty.json()["next_before_created_at"] is None
    assert too_small.status_code == 422
    assert too_large.status_code == 422


def test_session_history_cursor_uses_timestamp_and_id_order_with_backdated_rows(tmp_path) -> None:
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'cursor-order.db'}"))
    repository = app.state.repository
    session = repository.create_session()
    base = datetime(2025, 1, 1, 12, 0, 0)
    # IDs increase while timestamps move backward and tie, so ID-only paging skips rows.
    rows = [
        ("id-1-time-1", base + timedelta(seconds=1)),
        ("id-2-time-3", base + timedelta(seconds=3)),
        ("id-3-time-2", base + timedelta(seconds=2)),
        ("id-4-time-2", base + timedelta(seconds=2)),
        ("id-5-backdated", base),
    ]
    inserted = [
        repository.add_message(
            session.id, role="user", content=content, created_at=created_at
        )
        for content, created_at in rows
    ]

    with TestClient(app) as client:
        pages = []
        cursor = ""
        for _ in range(4):
            suffix = f"&{cursor}" if cursor else ""
            page = client.get(f"/api/v1/sessions/{session.id}?limit=2{suffix}").json()
            pages.append(page)
            if not page["has_more"]:
                break
            cursor = (
                f"before_created_at={page['next_before_created_at']}"
                f"&before_id={page['next_before_id']}"
            )

    assert [
        message["id"]
        for page in reversed(pages)
        for message in page["messages"]
    ] == [inserted[4].id, inserted[0].id, inserted[2].id, inserted[3].id, inserted[1].id]
    assert [
        message["content"]
        for page in reversed(pages)
        for message in page["messages"]
    ] == ["id-5-backdated", "id-1-time-1", "id-3-time-2", "id-4-time-2", "id-2-time-3"]
    for page in pages:
        timestamps_and_ids = [
            (message["created_at"], message["id"]) for message in page["messages"]
        ]
        assert timestamps_and_ids == sorted(timestamps_and_ids)


def test_session_history_rejects_partial_composite_cursors(tmp_path) -> None:
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'partial-cursor.db'}"))
    session = app.state.repository.create_session()

    with TestClient(app) as client:
        timestamp_only = client.get(
            f"/api/v1/sessions/{session.id}?before_created_at=2025-01-01T00:00:00"
        )
        id_only = client.get(f"/api/v1/sessions/{session.id}?before_id=1")

    assert timestamp_only.status_code == 422
    assert id_only.status_code == 422


def test_session_list_is_bounded_and_newest_first(tmp_path) -> None:
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'list.db'}"))
    created = [app.state.repository.create_session(title=f"chat-{index}") for index in range(5)]

    with TestClient(app) as client:
        everything = client.get("/api/v1/sessions").json()
        limited = client.get("/api/v1/sessions?limit=2").json()
        invalid = client.get("/api/v1/sessions?limit=0")

    assert len(everything) == 5
    assert [item["id"] for item in limited] == [item["id"] for item in everything[:2]]
    assert limited[0]["id"] == created[-1].id
    assert invalid.status_code == 422


def test_prompt_limit_comes_from_settings_not_a_hardcoded_schema_cap(tmp_path) -> None:
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'limit.db'}"))

    with TestClient(app) as client:
        over_setting = client.post(
            "/api/v1/chat/stream", json={"message": "x" * 13000, "mode": "coding"}
        )
        over_ceiling = client.post(
            "/api/v1/chat/stream", json={"message": "x" * 50001, "mode": "coding"}
        )

    # Above the configured 12,000-char limit: a typed in-stream error, not a schema rejection.
    assert over_setting.status_code == 200
    assert "INPUT_TOO_LONG" in over_setting.text
    assert over_ceiling.status_code == 422


def test_a_chat_can_only_be_created_with_a_mode_that_exists(tmp_path) -> None:
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'modes.db'}"))
    with TestClient(app) as client:
        assert client.post("/api/v1/sessions", json={"preferred_mode": "poetry"}).status_code == 422
        assert client.post("/api/v1/sessions", json={"preferred_mode": "stem"}).status_code == 200


def test_times_are_marked_as_utc_and_still_work_as_a_page_cursor(tmp_path) -> None:
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'times.db'}"))
    session = app.state.repository.create_session()
    for index in range(3):
        app.state.repository.add_message(session.id, role="user", content=f"message-{index}")

    with TestClient(app) as client:
        listed = client.get("/api/v1/sessions").json()[0]
        page = client.get(f"/api/v1/sessions/{session.id}?limit=1").json()
        cursor = page["next_before_created_at"]
        older = client.get(
            f"/api/v1/sessions/{session.id}",
            params={"before_created_at": cursor, "before_id": page["next_before_id"]},
        ).json()

    assert all(time.endswith("Z") for time in (listed["updated_at"], cursor))
    assert [message["content"] for message in older["messages"]] == ["message-0", "message-1"]
