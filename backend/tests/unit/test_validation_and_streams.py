import pytest

from app.context.schemas import MemoryItem, SpecialistContext
from app.models.lifecycle import ModelLifecycle
from app.models.think_filter import ThinkFilter
from app.routing.schema import deterministic_route_rule
from app.validation.arithmetic import check_arithmetic
from app.validation.code import validate_python_response
from app.validation.stem import validate_stem_response

# ---- arithmetic validator ---------------------------------------------------------------------


def test_arithmetic_accepts_correct_statements_and_rounding() -> None:
    report = check_arithmetic("12 x 4 = 48, then 20 / 5 = 4 and 22 / 7 = 3.14 and 2^3 = 8.")
    assert report.checked == 4
    assert report.mismatches == ()


def test_arithmetic_flags_wrong_statement_with_computed_value() -> None:
    report = check_arithmetic("So 12 × 4 = 50 for the total.")
    assert report.checked == 1
    assert report.mismatches == ("12 × 4 = 50 (computed 48)",)


@pytest.mark.parametrize(
    "text",
    [
        "0x10 = 16 in hex",  # hex literal is not multiplication
        "3 + 4 = 2 + 5 is false as an equality of expressions",  # right side is an expression
        "3x + 2 = 8, so x = 2",  # algebra
        "Version 1.2.3 = latest",  # not arithmetic
        "2 + 3 = 5 m/s^2",  # units after the result are fine and correct anyway
    ],
)
def test_arithmetic_ignores_non_arithmetic_text(text: str) -> None:
    assert check_arithmetic(text).mismatches == ()


def test_arithmetic_is_safe_against_huge_exponents_and_division_by_zero() -> None:
    assert check_arithmetic("9^999 = 1 and 5 / 0 = 1").checked == 0


def test_stem_validator_reports_invalid_for_inconsistent_arithmetic() -> None:
    result = validate_stem_response("Compute the work.", "W = 6 x 7 = 40 J")
    assert result.status == "invalid"
    assert "computed 42" in (result.detail or "")


def test_stem_validator_reports_valid_for_consistent_arithmetic_without_known_pattern() -> None:
    result = validate_stem_response("Compute the work.", "W = 6 x 7 = 42 J")
    assert result.status == "valid"


def test_stem_validator_is_not_applicable_without_checkable_statements() -> None:
    assert validate_stem_response("Why is the sky blue?", "Rayleigh scattering.").status == (
        "not_applicable"
    )


# ---- python validator -------------------------------------------------------------------------


def test_python_validator_recognises_py_fences_and_reports_the_reason() -> None:
    result = validate_python_response("```py\ndef broken(:\n    pass\n```")
    assert result.status == "invalid"
    assert "line 1" in (result.detail or "")
    assert validate_python_response("```py\nx = 1\n```").status == "valid"


# ---- think filter -----------------------------------------------------------------------------


def _run(chunks: list[str]) -> str:
    think = ThinkFilter()
    return "".join(think.feed(chunk) for chunk in chunks) + think.flush()


def test_think_filter_removes_reasoning_even_when_tags_are_split_across_chunks() -> None:
    assert _run(["<think>hidden</think>Answer"]) == "Answer"
    assert _run(["<thi", "nk>secret ", "reasoning</th", "ink>\n\nVisible"]) == "Visible"
    assert _run(["Before <think>x</think> after"]) == "Before after"
    assert _run(["<THINK>x</THINK>ok"]) == "ok"


def test_think_filter_keeps_literal_angle_brackets_and_drops_unterminated_reasoning() -> None:
    assert _run(["a < b and <thing>"]) == "a < b and <thing>"
    assert _run(["Intro <think>never closed"]) == "Intro "
    assert _run(["plain text"]) == "plain text"


# ---- lifecycle --------------------------------------------------------------------------------


class _Gateway:
    def __init__(self) -> None:
        self.unloaded: list[str] = []

    async def unload(self, model: str) -> None:
        self.unloaded.append(model)


async def test_lifecycle_never_unloads_the_router_model() -> None:
    gateway = _Gateway()
    lifecycle = ModelLifecycle(gateway, protected_models=lambda: {"qwen3:1.7b"})

    await lifecycle.prepare_specialist("qwen3:1.7b")  # router model doubling as a specialist
    await lifecycle.prepare_specialist("qwen2.5-coder:3b")
    await lifecycle.prepare_specialist("smollm2:1.7b")

    assert gateway.unloaded == ["qwen2.5-coder:3b"]


# ---- specialist prompt layout -----------------------------------------------------------------


def test_specialist_prompt_layout_background_up_front_focus_next_to_the_request() -> None:
    package = SpecialistContext(
        summary="User is building a calculator.",
        relevant_memory=[MemoryItem(id="m1", text="Language = Java 21")],
        recent_messages=[
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "hello"},
        ],
        current_goal="Ship the calculator",
        historical_changes=["Language history: Python -> Java 21."],
        current_message="Now add tests.",
    )

    messages = package.to_messages("SYSTEM")
    roles = [message["role"] for message in messages]

    # One background block before the dialogue; goal + history right before the request.
    assert roles == ["system", "system", "user", "assistant", "system", "user"]
    background = messages[1]["content"]
    assert "SESSION SUMMARY" in background and "Language = Java 21" in background
    assert "CURRENT PROJECT GOAL" not in background
    focus = messages[4]["content"]
    assert "CURRENT PROJECT GOAL" in focus and "Python -> Java 21" in focus
    assert messages[0]["content"] == "SYSTEM"
    assert messages[-1]["content"] == "Now add tests."


def test_dialogue_roles_alternate_even_with_focus_blocks() -> None:
    package = SpecialistContext(
        recent_messages=[
            {"role": "user", "content": "a"},
            {"role": "assistant", "content": "b"},
        ],
        current_goal="Goal",
        current_message="c",
    )
    dialogue = [m["role"] for m in package.to_messages("S") if m["role"] != "system"]
    assert dialogue == ["user", "assistant", "user"]


def test_specialist_prompt_without_context_is_just_system_and_user() -> None:
    messages = SpecialistContext(current_message="Hello").to_messages("SYSTEM")
    assert [message["role"] for message in messages] == ["system", "user"]


# ---- routing guardrail rules ------------------------------------------------------------------


@pytest.mark.parametrize(
    "prompt",
    [
        "What does the HTML element <div> do?",
        "How do I change the temperature setting in my python API call?",
        "Why does git force push rewrite history in this code review?",
    ],
)
def test_ambiguous_science_words_do_not_pull_code_questions_to_stem(prompt: str) -> None:
    route, rule = deterministic_route_rule(prompt)
    assert route.value != "stem"
    assert rule != "stem_weak"


def test_ambiguous_science_words_still_route_to_stem_without_code_context() -> None:
    assert deterministic_route_rule("How does light bend in water?") == (
        deterministic_route_rule("How does light bend in water?")[0],
        "stem_weak",
    )
    assert deterministic_route_rule("How does light bend in water?")[0].value == "stem"
