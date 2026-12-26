from app.config import Settings
from app.context.schemas import ContextAnalysis, MemoryChange, MemoryUpdate, SummaryUpdate
from app.context.service import ContextMemoryService
from app.core.context_manager import ContextManager
from app.persistence.repository import ChatRepository


def test_context_state_is_additive_and_survives_repository_reopen(tmp_path) -> None:
    database = tmp_path / "context.db"
    settings = Settings(database_url=f"sqlite:///{database}")
    repository = ChatRepository(settings)
    created = repository.create_session()
    repository.add_message(created.id, role="user", content="Use FastAPI.")

    service = ContextMemoryService(repository, settings)
    initial = service.get(created.id)

    assert initial.summary == ""
    assert initial.memory.is_empty()
    assert initial.summary_through_message_id is None

    reopened = ChatRepository(settings)
    assert [message.content for message in reopened.get_session(created.id).messages] == [
        "Use FastAPI."
    ]
    assert ContextMemoryService(reopened, settings).get(created.id).memory.is_empty()


def test_memory_updates_deduplicate_replace_and_respect_caps(tmp_path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'memory.db'}",
        memory_max_facts=1,
        memory_max_decisions=2,
    )
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    service = ContextMemoryService(repository, settings)

    first = service.apply_memory_update(
        session_id,
        MemoryUpdate(
            changes=[
                MemoryChange(category="facts", text="The backend uses FastAPI.", id="backend"),
                MemoryChange(category="decisions", text="Use MySQL.", id="database"),
            ]
        ),
        source_message_id=1,
        router_model="qwen3:0.6b",
    )
    duplicate = service.apply_memory_update(
        session_id,
        MemoryUpdate(changes=[MemoryChange(category="facts", text="The backend uses FastAPI.")]),
        source_message_id=2,
        router_model="qwen3:0.6b",
    )
    updated = service.apply_memory_update(
        session_id,
        MemoryUpdate(
            changes=[
                MemoryChange(
                    category="decisions",
                    action="update",
                    id="database",
                    text="Use PostgreSQL.",
                )
            ]
        ),
        source_message_id=3,
        router_model="qwen3:0.6b",
    )

    assert len(first.memory.facts) == 1
    assert len(duplicate.memory.facts) == 1
    assert [item.text for item in updated.memory.decisions] == ["Use PostgreSQL."]
    assert updated.last_memory_model == "qwen3:0.6b"


def test_memory_updates_replace_conflicting_decision_without_model_id(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'conflict.db'}")
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    service = ContextMemoryService(repository, settings)

    service.apply_memory_update(
        session_id,
        MemoryUpdate(
            changes=[MemoryChange(category="decisions", text="Use MySQL.")]
        ),
        source_message_id=1,
        router_model="qwen3:0.6b",
    )
    updated = service.apply_memory_update(
        session_id,
        MemoryUpdate(
            changes=[
                MemoryChange(
                    category="decisions", text="Use PostgreSQL instead of MySQL."
                )
            ]
        ),
        source_message_id=2,
        router_model="qwen3:0.6b",
    )

    assert [item.text for item in updated.memory.decisions] == [
        "Use PostgreSQL instead of MySQL."
    ]
    assert updated.memory.decisions[0].source_message_id == 2


def test_context_update_returns_persisted_timestamp(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'timestamp.db'}")
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    service = ContextMemoryService(repository, settings)

    updated = service.record_analysis(
        session_id,
        ContextAnalysis(topic="testing"),
        "qwen3:0.6b",
    )

    assert updated.updated_at is not None
    assert service.get(session_id).updated_at == updated.updated_at


def test_summary_batch_contains_only_messages_leaving_recent_window(tmp_path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'summary.db'}",
        context_turns=3,
        summary_trigger_turns=5,
    )
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    for index in range(8):
        repository.add_message(session_id, role="user", content=f"user-{index}")
        repository.add_message(session_id, role="assistant", content=f"assistant-{index}")

    batch = ContextMemoryService(repository, settings).summary_batch(session_id)

    assert batch is not None
    assert [message.content for message in batch.messages] == [
        "user-0",
        "assistant-0",
        "user-1",
        "assistant-1",
        "user-2",
        "assistant-2",
        "user-3",
        "assistant-3",
        "user-4",
        "assistant-4",
    ]
    assert batch.messages[-1].content != "assistant-7"


def test_long_conversation_keeps_raw_history_and_bounds_derived_context(tmp_path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'long.db'}",
        context_turns=6,
        summary_trigger_turns=8,
    )
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    for index in range(40):
        repository.add_message(session_id, role="user", content=f"User turn {index}.")
        repository.add_message(session_id, role="assistant", content=f"Assistant turn {index}.")
    service = ContextMemoryService(repository, settings)

    batch = service.summary_batch(session_id)
    assert batch is not None
    assert len(batch.messages) == 68
    service.apply_summary_update(
        session_id,
        SummaryUpdate(summary="A bounded summary of the earlier conversation."),
        through_message_id=batch.through_message_id,
        router_model="qwen3:0.6b",
    )

    assert len(repository.all_messages(session_id)) == 80
    assert service.summary_batch(session_id) is None
    assert len(service.get(session_id).summary) < settings.summary_max_chars


def test_summary_preserves_historical_language_and_gravity_changes(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'history-summary.db'}")
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    repository.add_message(
        session_id,
        role="user",
        content="Implement the projectile-motion calculator in Python.",
    )
    repository.add_message(
        session_id,
        role="user",
        content="Do not use Python. Use Java 21 as the final implementation language.",
    )
    repository.add_message(
        session_id,
        role="user",
        content="Use gravitational acceleration as 9.81 m/s².",
    )
    repository.add_message(
        session_id,
        role="user",
        content="Change the gravity constant to 9.80665 m/s² instead of 9.81.",
    )
    service = ContextMemoryService(repository, settings)

    service.apply_summary_update(
        session_id,
        SummaryUpdate(summary="The current implementation uses Java 21."),
        through_message_id=4,
        router_model="qwen3:0.6b",
    )

    summary = service.get(session_id).summary
    assert "Language history: Python -> Java 21." in summary
    assert "Gravity history: 9.81 -> 9.80665 m/s²." in summary


def test_specialist_context_includes_selected_memory_once_and_current_request_once(
    tmp_path,
) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'package.db'}", context_turns=2)
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    repository.add_message(session_id, role="user", content="We chose Java.")
    repository.add_message(session_id, role="assistant", content="Java is the current choice.")
    repository.add_message(session_id, role="user", content="Now implement it.")
    service = ContextMemoryService(repository, settings)
    state = service.apply_memory_update(
        session_id,
        MemoryUpdate(
            changes=[MemoryChange(category="decisions", text="Use Java.", id="language")]
        ),
        source_message_id=1,
        router_model="qwen3:0.6b",
    )
    analysis = ContextAnalysis(
        requires_history=True,
        requires_summary=False,
        relevant_memory_ids=[state.memory.decisions[0].id],
        recent_turns_needed=2,
        reference_detected=True,
    )

    package = ContextManager(
        repository,
        settings.context_turns,
        settings=settings,
        memory_service=service,
    ).build_specialist_context(
        session_id,
        5000,
        "Now implement it.",
        analysis,
    )
    messages = package.to_messages("SYSTEM")
    contents = [message["content"] for message in messages]

    assert contents[0] == "SYSTEM"
    assert sum(content == "Now implement it." for content in contents) == 1
    assert any("Use Java." in content for content in contents)
    assert all("Now implement it." not in content for content in contents[1:-1])


def test_specialist_context_exposes_current_goal_and_historical_changes(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'history-package.db'}")
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    for content in (
        "Implement the projectile-motion calculator in Python.",
        "Do not use Python. Use Java 21 as the final implementation language.",
        "Use gravitational acceleration as 9.81 m/s².",
        "Change the gravity constant to 9.80665 m/s² instead of 9.81.",
    ):
        repository.add_message(session_id, role="user", content=content)
    service = ContextMemoryService(repository, settings)
    service.apply_memory_update(
        session_id,
        MemoryUpdate(
            current_goal="Add unit tests for the projectile-motion calculator.",
            memory_worthy=True,
        ),
        source_message_id=4,
        router_model="qwen3:0.6b",
        source_text="The current goal is to add unit tests.",
    )

    package = ContextManager(
        repository,
        settings.context_turns,
        settings=settings,
        memory_service=service,
    ).build_specialist_context(
        session_id,
        5000,
        "What was the historical language and gravity change?",
        ContextAnalysis(
            requires_history=True,
            requires_summary=True,
            reference_detected=True,
            recent_turns_needed=2,
        ),
    )
    messages = package.to_messages("SYSTEM")
    contents = [message["content"] for message in messages]

    assert any("CURRENT PROJECT GOAL" in content for content in contents)
    assert any("Language history: Python -> Java 21." in content for content in contents)
    assert any("Gravity history: 9.81 -> 9.80665 m/s²." in content for content in contents)


def test_substantive_message_is_retained_when_router_returns_empty_update(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'router-empty.db'}")
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    service = ContextMemoryService(repository, settings)
    service.record_analysis(
        session_id,
        ContextAnalysis(topic="Projectile Motion Calculator"),
        "qwen3:0.6b",
    )

    state = service.apply_memory_update(
        session_id,
        MemoryUpdate(changes=[], memory_worthy=False),
        source_message_id=1,
        router_model="qwen3:0.6b",
        source_text=(
            "I am building a projectile-motion calculator. Use gravitational "
            "acceleration as 9.81 m/s². The user will enter initial velocity and "
            "launch angle. The program must calculate maximum height, horizontal "
            "range, and total flight time."
        ),
    )

    fact_text = " ".join(item.text.lower() for item in state.memory.facts)
    assert "9.81" in fact_text
    assert "initial velocity" in fact_text
    assert "maximum height" in fact_text
    assert state.memory.topics == ["Projectile Motion Calculator"]


def test_empty_router_update_keeps_implementation_decisions_and_constraints(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'router-empty-code.db'}")
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    service = ContextMemoryService(repository, settings)
    service.record_analysis(
        session_id,
        ContextAnalysis(topic="projectile motion"),
        "qwen3:0.6b",
    )

    state = service.apply_memory_update(
        session_id,
        MemoryUpdate(changes=[], memory_worthy=False),
        source_message_id=1,
        router_model="qwen3:0.6b",
        source_text=(
            "Now implement everything we discussed in Python. Use functions, "
            "validate that velocity is positive and angle is between 0 and 90 "
            "degrees, and print all results to two decimal places."
        ),
    )

    assert [item.text for item in state.memory.decisions] == [
        "Use Python as the implementation language.",
        "Use functions to organize the implementation.",
    ]
    assert {item.text for item in state.memory.constraints} == {
        "Initial velocity must be positive.",
        "Launch angle must be between 0 and 90 degrees.",
        "Format results to two decimal places.",
    }
    assert state.memory.current_goal == "Implement the projectile-motion calculator."


def test_empty_router_updates_replace_current_gravity_and_goal(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'router-empty-replacements.db'}")
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    service = ContextMemoryService(repository, settings)
    service.record_analysis(
        session_id,
        ContextAnalysis(topic="Projectile Motion Calculator"),
        "qwen3:0.6b",
    )

    first = service.apply_memory_update(
        session_id,
        MemoryUpdate(changes=[], memory_worthy=False),
        source_message_id=1,
        router_model="qwen3:0.6b",
        source_text="Use gravitational acceleration as 9.81 m/s² for the projectile calculator.",
    )
    assert [item.text for item in first.memory.facts if "Gravity" in item.text] == [
        "Gravity = 9.81 m/s²."
    ]

    changed = service.apply_memory_update(
        session_id,
        MemoryUpdate(changes=[], memory_worthy=False),
        source_message_id=2,
        router_model="qwen3:0.6b",
        source_text=(
            "Change one requirement: use 9.80665 m/s² as gravity from now on instead of 9.81."
        ),
    )
    assert [item.text for item in changed.memory.facts if "Gravity" in item.text] == [
        "Gravity = 9.80665 m/s²."
    ]

    goal = service.apply_memory_update(
        session_id,
        MemoryUpdate(changes=[], memory_worthy=False),
        source_message_id=3,
        router_model="qwen3:0.6b",
        source_text=(
            "Our current goal is now to add unit tests. We need tests for 0-degree input, "
            "45 degrees, invalid negative velocity, angle above 90, and a normal 30 m/s "
            "at 40-degree case."
        ),
    )
    assert goal.memory.current_goal == "Add unit tests for the projectile-motion calculator."
    assert {item.id for item in goal.memory.open_tasks} == {
        "zero-degree",
        "45-degree",
        "negative-velocity",
        "angle-over-90",
        "normal-case",
    }


def test_empty_router_update_handles_gravity_constant_and_degree_symbol_tasks(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'gravity-tasks.db'}")
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    service = ContextMemoryService(repository, settings)
    # In a real turn the analysis step records the session topic before memory is updated; the
    # projectile domain rules only run for a projectile topic.
    service.record_analysis(session_id, ContextAnalysis(topic="projectile motion"), "qwen3:0.6b")

    state = service.apply_memory_update(
        session_id,
        MemoryUpdate(changes=[], memory_worthy=False),
        source_message_id=1,
        router_model="qwen3:0.6b",
        source_text=(
            "Change the gravity constant to 9.80665 m/s² instead of 9.81. "
            "The goal now is to add unit tests. Test 0°, 45°, negative velocity, "
            "angle above 90°, and a normal 30 m/s at 40° case."
        ),
    )

    assert [item.text for item in state.memory.facts if item.id == "projectile-gravity"] == [
        "Gravity = 9.80665 m/s²."
    ]
    assert {item.id for item in state.memory.open_tasks} == {
        "zero-degree",
        "45-degree",
        "negative-velocity",
        "angle-over-90",
        "normal-case",
    }


def test_empty_router_update_extracts_offline_readability_constraints(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'offline-constraints.db'}")
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    service = ContextMemoryService(repository, settings)

    state = service.apply_memory_update(
        session_id,
        MemoryUpdate(changes=[], memory_worthy=False),
        source_message_id=1,
        router_model="qwen3:0.6b",
        source_text=(
            "The implementation must be fully offline. It must not use external APIs "
            "or third-party math libraries. Keep it readable for a first-year "
            "programming student."
        ),
    )

    assert {item.id for item in state.memory.constraints} == {
        "offline",
        "no-external-apis",
        "no-third-party-math",
        "first-year-readable",
    }


def test_unrelated_router_goal_does_not_replace_durable_project_goal(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'goal-isolation.db'}")
    repository = ChatRepository(settings)
    session_id = repository.create_session().id
    service = ContextMemoryService(repository, settings)
    service.record_analysis(
        session_id,
        ContextAnalysis(topic="projectile motion"),
        "qwen3:0.6b",
    )
    service.apply_memory_update(
        session_id,
        MemoryUpdate(changes=[], memory_worthy=False),
        source_message_id=1,
        router_model="qwen3:0.6b",
        source_text="Now implement everything we discussed in Python.",
    )

    state = service.apply_memory_update(
        session_id,
        MemoryUpdate(current_goal="Explain cloud computing", memory_worthy=True),
        source_message_id=2,
        router_model="qwen3:0.6b",
        source_text="Give me a short explanation of cloud computing.",
    )

    assert state.memory.current_goal == "Implement the projectile-motion calculator."
