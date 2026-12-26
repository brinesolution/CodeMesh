from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from evaluation.acceptance import (
    EXIT_INCOMPLETE,
    EXIT_OK,
    EXIT_QUALITY_FAILED,
    Thresholds,
    context_success,
    evaluate_acceptance,
    exit_code,
    ratio,
)
from evaluation.compare_context_reliability import (
    baseline_metrics,
    validate_report_shapes,
)
from evaluation.compare_context_reliability import main as compare_main

GOOD_SUMMARY = {
    "turn_count": 75, "missing_turns": 0, "chat_count": 5, "final_checks_passed": 5,
    "route_accuracy": 0.95, "response_check_accuracy": 0.9, "context_reference_turns": 60,
    "context_reference_accuracy": 0.9, "errors": 0,
}
CANDIDATE = {"summary": {
    "route_accuracy": 1.0, "complete_turns": 1, "missing_turns": 0,
    "context_reference_accuracy": None, "errors": 0,
}}


def good_turn(**overrides: object) -> dict[str, object]:
    turn: dict[str, object] = {
        "streaming": {"completed_normally": True},
        "actual": {"assistant_output": "answer", "route": "stem"},
        "expected": {"route": "stem"},
        "assessment": {"status": "PASS"},
    }
    turn.update(overrides)
    return turn


def test_ratio_is_not_available_when_nothing_was_measured() -> None:
    assert ratio(0, 0) is None
    assert ratio(1, 4) == 0.25


def test_context_success_needs_history_and_a_passing_answer() -> None:
    history = {"recent_message_count": 3}
    assert context_success({"context_observation": history, "assessment": {"passed": True}})
    assert not context_success({"context_observation": history, "assessment": {"passed": False}})
    assert not context_success(
        {"context_observation": {"recent_message_count": 0}, "assessment": {"passed": True}}
    )
    assert context_success(
        {"context_observation": {"reference_detected": True}, "assessment": {"passed": True}}
    )


def test_completed_passing_run_exits_zero() -> None:
    acceptance = evaluate_acceptance(GOOD_SUMMARY, Thresholds())
    assert acceptance == {"run_completed": True, "quality_passed": True, "failures": []}
    assert exit_code(acceptance) == EXIT_OK


@pytest.mark.parametrize(
    ("override", "fragment"),
    [
        ({"route_accuracy": 0.5}, "route accuracy"),
        ({"response_check_accuracy": 0.2}, "response check accuracy"),
        ({"context_reference_accuracy": 0.1}, "context accuracy"),
        ({"errors": 2}, "stream error"),
        ({"final_checks_passed": 3}, "final checks"),
        ({"route_accuracy": None}, "not measured"),
    ],
)
def test_each_quality_failure_exits_nonzero_even_when_every_turn_completed(
    override: dict[str, object], fragment: str
) -> None:
    acceptance = evaluate_acceptance({**GOOD_SUMMARY, **override}, Thresholds())
    assert acceptance["run_completed"] is True
    assert acceptance["quality_passed"] is False
    assert any(fragment in failure for failure in acceptance["failures"])
    assert exit_code(acceptance) == EXIT_QUALITY_FAILED


def test_incomplete_run_has_its_own_exit_code() -> None:
    acceptance = evaluate_acceptance({**GOOD_SUMMARY, "missing_turns": 2}, Thresholds())
    assert acceptance["run_completed"] is False
    assert exit_code(acceptance) == EXIT_INCOMPLETE


def test_context_accuracy_is_not_required_when_no_turn_needs_context() -> None:
    summary = {**GOOD_SUMMARY, "context_reference_turns": 0, "context_reference_accuracy": None}
    assert evaluate_acceptance(summary, Thresholds())["quality_passed"] is True


@pytest.mark.parametrize("turn", [{}, {"streaming": {}}, good_turn(actual={"route": "stem"})])
def test_incomplete_baseline_turns_are_rejected(turn: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="Baseline chat 1 turn 1"):
        validate_report_shapes({"chats": [{"turns": [turn]}]}, CANDIDATE)


def test_context_required_turn_needs_an_observation() -> None:
    turn = good_turn(expected={"route": "stem", "context_requirements": ["x"]})
    with pytest.raises(ValueError, match="referenced_required_prior_information"):
        validate_report_shapes({"chats": [{"turns": [turn]}]}, CANDIDATE)


def test_baseline_without_context_turns_reports_na_instead_of_a_perfect_score() -> None:
    metrics = baseline_metrics({"chats": [{"turns": [good_turn()]}]})
    assert metrics["context_reference_turns"] == 0
    assert metrics["context_reference_accuracy"] is None
    assert metrics["route_accuracy"] == 1.0


def test_cli_rejects_a_baseline_with_no_turns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    baseline = tmp_path / "baseline.json"
    candidate = tmp_path / "candidate.json"
    baseline.write_text(json.dumps({"chats": []}), encoding="utf-8")
    candidate.write_text(json.dumps(CANDIDATE), encoding="utf-8")
    monkeypatch.setattr(
        sys, "argv",
        ["compare.py", "--baseline", str(baseline), "--candidate", str(candidate)],
    )
    with pytest.raises(SystemExit) as result:
        compare_main()
    assert result.value.code == 2
    assert "no turns" in capsys.readouterr().err


def test_cli_reports_na_deltas(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    baseline = tmp_path / "baseline.json"
    candidate = tmp_path / "candidate.json"
    output = tmp_path / "out.json"
    baseline.write_text(json.dumps({"chats": [{"turns": [good_turn()]}]}), encoding="utf-8")
    candidate.write_text(json.dumps(CANDIDATE), encoding="utf-8")
    monkeypatch.setattr(
        sys, "argv",
        ["compare.py", "--baseline", str(baseline), "--candidate", str(candidate),
         "--output", str(output)],
    )
    assert compare_main() == 0
    delta = json.loads(output.read_text(encoding="utf-8"))["delta"]
    assert delta["context_reference_accuracy"] is None
    assert delta["route_accuracy"] == 0.0
