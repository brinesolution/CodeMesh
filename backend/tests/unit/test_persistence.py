import pytest
from sqlalchemy.exc import OperationalError

from app.config import Settings
from app.persistence.repository import ChatRepository, title_from


def test_sessions_and_messages_survive_repository_reopen(tmp_path) -> None:
    database = tmp_path / "codemesh.db"
    settings = Settings(database_url=f"sqlite:///{database}")
    repository = ChatRepository(settings)
    created = repository.create_session("coding")
    repository.add_message(created.id, role="user", content="Write a function.")
    repository.add_message(created.id, role="assistant", content="```python\npass\n```")

    reopened = ChatRepository(settings)
    loaded = reopened.get_session(created.id)

    assert loaded is not None
    assert loaded.title == "Write a function."
    assert [message.role for message in loaded.messages] == ["user", "assistant"]
    assert reopened.recent_messages(created.id, 1)[0].role == "assistant"


def test_context_mesh_history_queries_keep_newest_bounded_rows_in_chronological_order(
    tmp_path,
) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'history.db'}")
    repository = ChatRepository(settings)
    session = repository.create_session()

    for index in range(5):
        repository.add_context_run(
            session.id,
            current_message_id=None,
            response_message_id=None,
            expert="coding",
            model="test-model",
            router_model=None,
            summary_included=False,
            memory_ids=[],
            recent_message_ids=[],
            approx_context_size=index,
            context_analysis={},
            max_per_session=10,
        )
        repository.create_maintenance_run(
            session.id, user_message_id=None, response_message_id=None
        )
        repository.add_memory_event(
            session.id,
            memory_id=f"memory-{index}",
            category="facts",
            event_type="added",
            old_value=None,
            new_value=str(index),
            source_message_id=None,
        )

    assert [run.approx_context_size for run in repository.list_context_runs(session.id, 2)] == [
        3,
        4,
    ]
    assert len(repository.list_maintenance_runs(session.id, 2)) == 2
    assert [event.new_value for event in repository.list_memory_events(session.id, 2)] == [
        "3",
        "4",
    ]


def test_database_probe_reports_connection_failure_then_real_recovery(
    tmp_path, monkeypatch
) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'probe.db'}")
    repository = ChatRepository(settings)
    original_connect = repository.engine.connect

    def fail_connect():
        raise OperationalError("SELECT 1", {}, RuntimeError("controlled failure"))

    monkeypatch.setattr(repository.engine, "connect", fail_connect)

    assert repository.check_database() is False

    monkeypatch.setattr(repository.engine, "connect", original_connect)
    assert repository.check_database() is True



def test_bounded_history_queries_load_only_what_they_need(tmp_path) -> None:
    from app.config import Settings
    from app.persistence.repository import ChatRepository

    repository = ChatRepository(Settings(database_url=f"sqlite:///{tmp_path / 'bounded.db'}"))
    session = repository.create_session()
    other = repository.create_session()
    ids = []
    for index in range(6):
        ids.append(repository.add_message(session.id, role="user", content=f"u{index}").id)
        ids.append(repository.add_message(session.id, role="assistant", content=f"a{index}").id)
    repository.add_message(other.id, role="user", content="other")

    assert repository.count_user_messages(session.id) == 6
    assert repository.count_user_messages(other.id) == 1
    assert [m.id for m in repository.messages_after(session.id, ids[7])] == ids[8:]
    assert len(repository.messages_after(session.id, None)) == 12
    # Most recent N user messages, oldest first; other sessions never leak in.
    assert repository.user_message_contents(session.id, limit=3) == ["u3", "u4", "u5"]


@pytest.mark.parametrize(
    ("message", "title"),
    [
        ("Write merge sort\n  in Java.", "Write merge sort in Java."),
        ("   ", "New chat"),
        (
            "I'm building a habit tracker app called Streakly. My goal is to launch the beta.",
            "I'm building a habit tracker app called Streakly. My goal is to launch…",
        ),
        ("x" * 100, "x" * 72 + "…"),
    ],
)
def test_a_chat_title_is_one_line_and_not_cut_inside_a_word(message, title):
    assert title_from(message) == title
