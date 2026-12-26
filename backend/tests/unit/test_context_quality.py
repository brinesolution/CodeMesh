import pytest

from app.config import Settings
from app.context.relevance import best_matches, score_documents, tokenize
from app.context.schemas import ContextAnalysis, MemoryUpdate
from app.context.service import ContextMemoryService
from app.core.context_manager import ContextManager, normalize_dialogue, truncate_middle
from app.persistence.repository import ChatRepository


def _setup(tmp_path, **settings_overrides):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'q.db'}", **settings_overrides)
    repository = ChatRepository(settings)
    service = ContextMemoryService(repository, settings)
    manager = ContextManager(
        repository, settings.context_turns, settings=settings, memory_service=service
    )
    return settings, repository, service, manager


def _remember(service, session_id, items):
    """items: (category, id, text) tuples applied through the real update path."""
    from app.context.schemas import MemoryChange

    service.apply_memory_update(
        session_id,
        MemoryUpdate(
            changes=[MemoryChange(category=c, id=i, text=t) for c, i, t in items],
            memory_worthy=True,
        ),
        source_message_id=1,
        router_model="m",
        source_text="remember these project details please",
    )


# ---- relevance scoring ------------------------------------------------------------------------


def test_tokenizer_drops_stopwords_and_splits_identifiers() -> None:
    tokens = tokenize("What is the calculate_acceleration function?")
    assert "calculate_acceleration" in tokens and "calculate" in tokens
    assert "the" not in tokens and "what" not in tokens


def test_rare_terms_outweigh_common_terms() -> None:
    docs = ["we use python for everything", "python python python", "the budget is 5000 rupees"]
    scores = score_documents("what is the budget", docs)
    assert scores[2] > scores[0] and scores[2] > scores[1]
    assert score_documents("", docs) == [0.0, 0.0, 0.0]


def test_best_matches_needs_real_overlap_not_one_common_word() -> None:
    docs = [
        "Here is a function that sorts a list.",
        "The deadline for the mobile launch is 15 December.",
        "Thanks, that works.",
    ]
    assert best_matches("write a function for the parser", docs) == []  # only "function" shared
    assert best_matches("when is the mobile launch deadline", docs) == [1]
    # One distinctive identifier is enough on its own.
    assert best_matches(
        "rename calculate_acceleration", ["def calculate_acceleration(f, m): ..."]
    ) == [0]


# ---- memory ranking ---------------------------------------------------------------------------


def test_memory_is_ranked_by_relevance_then_category_and_packed_in_that_order(tmp_path) -> None:
    _, repository, service, _ = _setup(tmp_path)
    session_id = repository.create_session().id
    _remember(
        service,
        session_id,
        [
            ("facts", "f1", "The office is in Pune."),
            ("facts", "f2", "Project budget = 5000 rupees."),
            ("constraints", "c1", "Never use external APIs."),
            ("preferences", "p1", "Prefer short answers."),
        ],
    )
    state = service.get(session_id)

    ranked = service.memory_items_for_context(
        state,
        ContextAnalysis(requires_history=True),
        include_all=True,
        query="What is the budget for the project?",
    )

    assert ranked[0].id == "f2"  # the lexical match outranks a higher-priority category
    assert ranked[1].id == "c1"  # then constraints before loose facts/preferences
    assert {item.id for item in ranked} == {"f1", "f2", "c1", "p1"}


def test_many_memory_items_keep_only_relevant_or_high_priority_ones(tmp_path) -> None:
    _, repository, service, _ = _setup(tmp_path)
    session_id = repository.create_session().id
    items = [("facts", f"f{i}", f"Unrelated trivia number {i}.") for i in range(14)]
    items += [
        ("facts", "needle", "The database is PostgreSQL."),
        ("constraints", "c1", "Be concise."),
    ]
    _remember(service, session_id, items)

    ranked = service.memory_items_for_context(
        service.get(session_id),
        ContextAnalysis(requires_history=True),
        include_all=True,
        query="Which database do we use?",
    )

    assert [item.id for item in ranked][:2] == ["needle", "c1"]
    assert len(ranked) < 16  # the irrelevant trivia is pruned once there are many items


def test_router_selected_ids_rank_first_but_do_not_filter_everything_else(tmp_path) -> None:
    _, repository, service, _ = _setup(tmp_path)
    session_id = repository.create_session().id
    _remember(service, session_id, [("facts", "a", "Alpha fact."), ("facts", "b", "Beta fact.")])

    ranked = service.memory_items_for_context(
        service.get(session_id),
        ContextAnalysis(relevant_memory_ids=["b"]),
        include_all=True,
        query="alpha",
    )

    assert [item.id for item in ranked][0] == "b"  # the router's pick leads ...
    assert {item.id for item in ranked} == {"a", "b"}  # ... without hiding the rest


@pytest.mark.parametrize(
    "text", ["Summarize the final specification.", "Give me a recap so far", "Overview please"]
)
def test_overview_requests_keep_all_memory_even_with_a_single_router_pick(tmp_path, text) -> None:
    _, repository, service, _ = _setup(tmp_path)
    session_id = repository.create_session().id
    items = [("facts", f"f{i}", f"Unrelated trivia number {i}.") for i in range(14)]
    items += [("decisions", "d1", "Use Java 21.")]
    _remember(service, session_id, items)

    ranked = service.memory_items_for_context(
        service.get(session_id),
        ContextAnalysis(requires_history=True, relevant_memory_ids=["d1"]),
        include_all=True,
        query=text,
    )

    assert len(ranked) == 15  # nothing pruned for a whole-picture request
    assert ranked[0].id == "d1"


# ---- context assembly -------------------------------------------------------------------------


def test_long_summary_cannot_starve_recent_turns(tmp_path) -> None:
    from app.context.schemas import SummaryUpdate

    settings, repository, service, manager = _setup(tmp_path, context_turns=3)
    session_id = repository.create_session().id
    for i in range(3):
        repository.add_message(session_id, role="user", content=f"question {i}")
        repository.add_message(session_id, role="assistant", content=f"answer {i}")
    service.apply_summary_update(
        session_id,
        SummaryUpdate(summary="Earlier we discussed many things. " * 200),
        through_message_id=1,
        router_model="m",
    )

    package = manager.build_specialist_context(
        session_id, 2000, "next", ContextAnalysis(requires_history=True)
    )

    assert len(package.summary) <= 700  # 35% of the 2000-char budget
    assert [m["content"] for m in package.recent_messages][-1] == "answer 2"


def test_oversized_message_is_shortened_in_the_middle_not_dropped() -> None:
    text = "HEAD-" + "x" * 5000 + "-TAIL"
    shortened = truncate_middle(text, 600)
    assert len(shortened) <= 600
    assert shortened.startswith("HEAD-") and shortened.endswith("-TAIL")
    assert "characters omitted" in shortened
    assert truncate_middle("short", 600) == "short"


def test_dialogue_is_normalized_to_alternating_roles_starting_with_user() -> None:
    messages = [
        {"role": "assistant", "content": "orphan reply"},
        {"role": "user", "content": "first try"},
        {"role": "user", "content": "second try after an error"},
        {"role": "assistant", "content": "answer"},
    ]
    assert normalize_dialogue(messages) == [
        {"role": "user", "content": "first try\n\nsecond try after an error"},
        {"role": "assistant", "content": "answer"},
    ]
    assert normalize_dialogue([]) == []


def test_older_relevant_messages_are_recalled_outside_the_recent_window(tmp_path) -> None:
    _, repository, _, manager = _setup(tmp_path, context_turns=2)
    session_id = repository.create_session().id
    repository.add_message(session_id, role="user", content="Please write calculate_acceleration.")
    repository.add_message(
        session_id,
        role="assistant",
        content="```python\ndef calculate_acceleration(force, mass):\n    return force / mass\n```",
    )
    for i in range(6):  # push those turns out of the 2-turn recent window
        repository.add_message(
            session_id, role="user", content=f"What is the capital of country {i}?"
        )
        repository.add_message(session_id, role="assistant", content=f"The capital is city {i}.")
    current = repository.add_message(
        session_id, role="user", content="Add a ValueError check to calculate_acceleration."
    )

    package = manager.build_specialist_context(
        session_id,
        12000,
        "Add a ValueError check to calculate_acceleration.",
        ContextAnalysis(requires_history=True),
        current_message_id=current.id,
    )

    recalled = " ".join(m["content"] for m in package.recalled_messages)
    assert "def calculate_acceleration(force, mass)" in recalled
    assert not set(package.recalled_message_ids) & set(package.recent_message_ids)
    assert current.id not in package.recalled_message_ids
    block = package.to_messages("SYSTEM")[1]["content"]
    assert "RELEVANT EARLIER MESSAGES" in block


def test_unrelated_prompts_do_not_pull_in_old_messages(tmp_path) -> None:
    _, repository, _, manager = _setup(tmp_path, context_turns=2)
    session_id = repository.create_session().id
    for i in range(6):
        repository.add_message(session_id, role="user", content=f"Tell me about volcano {i}.")
        repository.add_message(session_id, role="assistant", content=f"Volcano {i} is old.")
    current = repository.add_message(
        session_id, role="user", content="Explain quantum entanglement."
    )

    package = manager.build_specialist_context(
        session_id,
        12000,
        "Explain quantum entanglement.",
        ContextAnalysis(),
        current_message_id=current.id,
    )

    assert package.recalled_messages == []


@pytest.mark.parametrize("trivial", ["ok", "thanks", "yes"])
def test_trivial_replies_never_trigger_recall(tmp_path, trivial) -> None:
    _, repository, _, manager = _setup(tmp_path, context_turns=2)
    session_id = repository.create_session().id
    for i in range(5):
        repository.add_message(session_id, role="user", content=f"ok thanks yes message {i}")
        repository.add_message(session_id, role="assistant", content=f"reply {i}")
    current = repository.add_message(session_id, role="user", content=trivial)

    package = manager.build_specialist_context(
        session_id, 12000, trivial, ContextAnalysis(), current_message_id=current.id
    )

    assert package.recalled_messages == []


# ---- round 2: pending work -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Implement the remaining part from our decisions.", True),
        ("What are the next steps?", True),
        ("Write the tests we planned.", True),
        ("What is the capital of France?", False),
        ("Explain recursion.", False),
    ],
)
def test_pending_work_detection(text: str, expected: bool) -> None:
    from app.context.relevance import references_pending_work

    assert references_pending_work(text) is expected


def test_open_tasks_survive_pruning_and_are_boosted_for_remaining_work(tmp_path) -> None:
    _, repository, service, _ = _setup(tmp_path)
    session_id = repository.create_session().id
    items = [("facts", f"f{i}", f"Unrelated trivia number {i}.") for i in range(14)]
    items += [
        ("open_tasks", "t1", "Test a 0-degree input."),
        ("open_tasks", "t2", "Reject negative velocity."),
    ]
    _remember(service, session_id, items)

    ranked = service.memory_items_for_context(
        service.get(session_id),
        ContextAnalysis(requires_history=True),
        include_all=True,
        query="Implement the remaining part from our decisions.",
    )

    assert [item.id for item in ranked][:2] == ["t1", "t2"] or {"t1", "t2"} <= {
        item.id for item in ranked[:3]
    }
    # Even for an unrelated request, pending work is never pruned as noise.
    unrelated = service.memory_items_for_context(
        service.get(session_id),
        ContextAnalysis(requires_history=True),
        include_all=True,
        query="Tell me a joke about cats.",
    )
    assert {"t1", "t2"} <= {item.id for item in unrelated}


def test_open_tasks_appear_beside_the_request_only_when_asked_about_remaining_work(
    tmp_path,
) -> None:
    _, repository, service, manager = _setup(tmp_path)
    session_id = repository.create_session().id
    _remember(service, session_id, [("open_tasks", "t1", "Test a 0-degree input.")])
    repository.add_message(session_id, role="user", content="earlier")
    repository.add_message(session_id, role="assistant", content="reply")

    asked = manager.build_specialist_context(
        session_id, 8000, "Implement the remaining part.", ContextAnalysis(requires_history=True)
    )
    other = manager.build_specialist_context(
        session_id, 8000, "Tell me a joke.", ContextAnalysis(requires_history=True)
    )

    assert asked.open_tasks == ["Test a 0-degree input."]
    assert "OPEN TASKS" in asked.to_messages("S")[-2]["content"]
    assert other.open_tasks == []
