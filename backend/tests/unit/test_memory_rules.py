"""What the chat remembers must be something the user really stated as lasting."""

import pytest

from app.config import Settings
from app.context.extraction import extract_durable_memory, historical_project_changes
from app.context.notes import candidate_sentences
from app.context.schemas import MemoryChange, MemoryUpdate
from app.context.service import ContextMemoryService
from app.persistence.repository import ChatRepository


@pytest.mark.parametrize(
    "message",
    [
        "My database is not connecting",
        "The database is slow today",
        "Why is my database Redis so slow?",
        "What database did we choose, MongoDB or PostgreSQL?",
        "The deadline is unclear",
        "The deadline may slip",
        "The platform crashes on Windows when I open the app.",
        "Which platforms are best, Android or iOS?",
        "My internet is offline and nothing works",
        "I have no API key",
        "I am getting an error without any API response",
        "Round 3.456 to 2 decimal places.",
        "I'm a first-year engineering student",
        "Write merge sort in Python.",
        "How do I implement a queue in python?",
        "Implement a stack in Java",
        "Do not use Python.",
        "I don't want to use Python",
        "Replace the tyre with a new one",
        "What does this do?\n```yaml\ndatabase: MongoDB\n```",
        "What is the goal of life",
        "Is the deadline 5 May?",
    ],
)
def test_fixed_rules_store_nothing_for(message: str) -> None:
    update = extract_durable_memory(message)

    assert update.changes == []
    assert update.current_goal is None


@pytest.mark.parametrize(
    ("message", "text"),
    [
        ("Can you change the database to PostgreSQL?", "Database = PostgreSQL."),
        ("Migrate the database from MySQL to PostgreSQL", "Database = PostgreSQL."),
        ("The deadline is 5 May 2027.", "Project deadline = 5 May 2027."),
        ("The deadline has been moved to next Friday", "Project deadline = next Friday."),
        ("Deadline: 2027-01-15", "Project deadline = 2027-01-15."),
        ("Budget is $5000", "Budget = $5000."),
        ("The project budget is ₹2 lakh", "Project budget = ₹2 lakh."),
        ("Platforms are Android and iOS", "Platforms = Android and iOS."),
        ("Use Go instead.", "Use Go as the implementation language."),
        ("Do not use Python. Use Java 21 instead.", "Use Java 21 as the implementation language."),
        ("Never use external APIs", "Do not use external APIs."),
    ],
)
def test_fixed_rules_store_clear_statements(message: str, text: str) -> None:
    assert text in [change.text for change in extract_durable_memory(message).changes]


def test_a_stated_goal_is_kept_in_the_users_words() -> None:
    update = extract_durable_memory("Our goal is to launch the beta by June.")
    assert update.current_goal == "Launch the beta by June."


def test_history_ignores_problems_and_questions() -> None:
    messages = [
        "The database is MongoDB.",
        "My database is not connecting",
        "Is the database Redis?",
        "Change the database to PostgreSQL.",
    ]
    assert historical_project_changes(messages) == [
        "project.database history: Database = MongoDB -> Database = PostgreSQL."
    ]


@pytest.mark.parametrize(
    "message",
    [
        "What is the capital of France?",
        "Write a Python function that sorts a list.",
        "Can you help me fix this bug?",
        "My printer is not working.",
        "It gives a syntax error on line 5",
        "A car travels 120 km in 2 hours.",
        "thanks for the help with my essay",
        "Remember this preference.",
        "x = 5",
        "```python\nmy_app = 1\n```",
    ],
)
def test_nothing_is_asked_about(message: str) -> None:
    assert candidate_sentences(message) == []


def test_only_the_users_own_lasting_sentences_are_candidates() -> None:
    message = (
        "I'm vegetarian and allergic to nuts. Suggest a dinner. What goes with rice? "
        "Please remember that my exam is on 12 May. Give answers in short bullets from now on."
    )
    assert candidate_sentences(message) == [
        "I'm vegetarian and allergic to nuts.",
        "My exam is on 12 May.",
        "Give answers in short bullets from now on.",
    ]


@pytest.mark.parametrize(
    ("message", "date"),
    [
        ("My goal is to launch the beta by 15 February.", "15 February"),
        ("Change the launch date: the beta now launches on 1 March instead.", "1 March"),
        ("We want to go live in 3 months.", "in 3 months"),
        ("The app ships next Friday.", "next Friday"),
        ("Our first release will be in June 2027.", "June 2027"),
    ],
)
def test_a_planned_launch_is_the_project_deadline(message, date) -> None:
    changes = extract_durable_memory(message).changes

    assert [item.text for item in changes if item.key == "project.deadline"] == [
        f"Project deadline = {date}."
    ]


@pytest.mark.parametrize(
    "message",
    [
        "We will not launch by 15 February.",
        "Can we launch by 15 February?",
        "Apple launches on 12 September.",
        "The rocket launched on 5 May.",
        "I launched the game and it crashed on Friday.",
        "Explain how to launch a kernel module.",
    ],
)
def test_other_launches_are_not_the_project_deadline(message) -> None:
    changes = extract_durable_memory(message).changes

    assert not [item for item in changes if item.key == "project.deadline"]


def test_moving_the_deadline_also_moves_it_in_the_goal(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'deadline.db'}")
    repository = ChatRepository(settings)
    session = repository.create_session()
    service = ContextMemoryService(repository, settings)

    for text in (
        "I'm building a habit tracker app. My goal is to launch the beta by 15 February.",
        "Change the launch date: the beta now launches on 1 March instead.",
    ):
        message = repository.add_message(session.id, role="user", content=text)
        # What the small model proposes: every sentence about the user, sorted into a kind.
        proposed = [
            MemoryChange(category="decisions", text=item) for item in candidate_sentences(text)
        ]
        service.apply_memory_update(
            session.id,
            MemoryUpdate(changes=proposed, memory_worthy=bool(proposed)),
            source_message_id=message.id,
            router_model="qwen3:0.6b",
            source_text=text,
        )

    memory = service.get(session.id).memory
    assert memory.current_goal == "Launch the beta by 1 March."
    assert [item.text for item in memory.facts] == ["Project deadline = 1 March."]
    assert not any("goal" in item.text.lower() for item in memory.decisions)
