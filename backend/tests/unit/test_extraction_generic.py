import pytest

from app.context.extraction import extract_durable_memory, infer_project_topic, project_label


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        (
            "I am building a projectile-motion calculator with maximum height.",
            "Projectile Motion Calculator",
        ),
        ("I'm creating a weather app for my city.", "Weather App"),
        ("Let's build a simple expense tracker", "Simple Expense Tracker"),
        ("Write a Python function that sorts a list.", None),
        ("Explain how a calculator works.", None),
    ],
)
def test_project_topic_is_inferred_generically(message: str, expected: str | None) -> None:
    assert infer_project_topic(message) == expected


def test_project_label_wording() -> None:
    assert project_label("Projectile Motion Calculator") == "projectile-motion calculator"
    assert project_label("Weather App") == "weather app"
    assert project_label("Garden") == "garden project"
    assert project_label(None) == "current project"


def test_generic_constraints_use_the_actual_topic_not_a_hard_coded_one() -> None:
    update = extract_durable_memory(
        "I am building a weather app. It must work fully offline and use no external APIs."
    )
    constraints = [change for change in update.changes if change.category == "constraints"]
    assert {change.id for change in constraints} == {"offline", "no-external-apis"}
    assert {change.topic for change in constraints} == {"Weather App"}
    assert "Projectile" not in repr(update)


def test_constraints_without_any_topic_are_not_labelled_with_a_domain() -> None:
    update = extract_durable_memory("The implementation must be fully offline.")
    assert [change.topic for change in update.changes] == [None]
    assert update.current_goal is None


def test_projectile_rules_never_fire_in_an_unrelated_project() -> None:
    message = (
        "Our current goal is to add unit tests. Test 0 degrees, reject negative velocity, "
        "and the angle must be between 0 and 90."
    )
    unrelated = extract_durable_memory(message, current_topic="Weather App")
    assert not {change.id for change in unrelated.changes} & {
        "zero-degree",
        "negative-velocity",
        "angle-range",
    }
    assert unrelated.current_goal == "Add unit tests for the weather app."

    related = extract_durable_memory(message, current_topic="Projectile Motion Calculator")
    assert {"zero-degree", "negative-velocity", "angle-range"} <= {c.id for c in related.changes}


def test_goal_for_an_unknown_project_stays_neutral() -> None:
    update = extract_durable_memory("Now implement everything we discussed in Python.")
    assert update.current_goal == "Implement the current project."


def test_projectile_rules_stay_active_for_the_session_even_when_the_turn_topic_drifts() -> None:
    # Live finding: the small router labelled these turns "gravity constant" / "unit testing",
    # so topic-gated rules skipped them. Remembered session topics keep the pack on.
    message = (
        "Change the gravity constant to 9.80665 m/s² instead of 9.81. The goal now is to add "
        "unit tests. Test 0°, 45°, negative velocity, angle above 90°, and a normal 30 m/s "
        "at 40° case."
    )
    drifted = extract_durable_memory(
        message,
        current_topic="gravity constant",
        known_topics=["Projectile Motion Calculator"],
    )
    ids = {change.id for change in drifted.changes}
    assert {"projectile-gravity", "zero-degree", "45-degree", "negative-velocity"} <= ids

    unrelated = extract_durable_memory(
        message, current_topic="gravity constant", known_topics=["Weather App"]
    )
    assert "projectile-gravity" not in {change.id for change in unrelated.changes}
    assert not {c.id for c in unrelated.changes} & {"zero-degree", "angle-over-90"}


def test_a_bare_implement_request_is_a_weak_goal_signal() -> None:
    weak = extract_durable_memory(
        "Implement the remaining part from our decisions.", current_topic="Projectile Motion"
    )
    assert weak.current_goal is not None and weak.goal_explicit is False

    explicit = extract_durable_memory("The goal now is to add unit tests for it.")
    assert explicit.goal_explicit is True


def test_weak_goal_never_replaces_an_explicit_goal_but_can_seed_one(tmp_path) -> None:
    from app.config import Settings
    from app.context.schemas import ContextAnalysis, MemoryUpdate
    from app.context.service import ContextMemoryService
    from app.persistence.repository import ChatRepository

    settings = Settings(database_url=f"sqlite:///{tmp_path / 'goal.db'}")
    repository = ChatRepository(settings)
    service = ContextMemoryService(repository, settings)
    session_id = repository.create_session().id
    service.record_analysis(session_id, ContextAnalysis(topic="projectile motion"), "m")

    service.apply_memory_update(
        session_id,
        MemoryUpdate(changes=[], memory_worthy=False),
        source_message_id=1,
        router_model="m",
        source_text="Implement the projectile calculator in Java.",
    )
    assert (
        service.get(session_id).memory.current_goal == "Implement the projectile-motion calculator."
    )

    service.apply_memory_update(
        session_id,
        MemoryUpdate(changes=[], memory_worthy=False),
        source_message_id=2,
        router_model="m",
        source_text="The goal now is to add unit tests.",
    )
    explicit_goal = service.get(session_id).memory.current_goal
    assert explicit_goal == "Add unit tests for the projectile-motion calculator."

    service.apply_memory_update(
        session_id,
        MemoryUpdate(changes=[], memory_worthy=False),
        source_message_id=3,
        router_model="m",
        source_text="Implement the remaining part from our decisions.",
    )
    assert service.get(session_id).memory.current_goal == explicit_goal


def test_goal_names_the_stable_project_not_the_routers_per_turn_topic() -> None:
    # Live finding: the router's topic drifted to "unit tests for projectile motion calculator"
    # and produced the goal "Add unit tests for the unit-tests-for-projectile-motion calculator."
    update = extract_durable_memory(
        "The goal now is to add unit tests.",
        current_topic="Unit tests for projectile motion calculator",
        known_topics=["Projectile Motion Calculator"],
    )
    assert update.current_goal == "Add unit tests for the projectile-motion calculator."

    other = extract_durable_memory(
        "The goal now is to add unit tests.",
        current_topic="Testing the thing",
        known_topics=["Weather App"],
    )
    assert other.current_goal == "Add unit tests for the weather app."
