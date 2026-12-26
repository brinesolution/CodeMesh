"""Scoring helpers and acceptance gate for the five-chat benchmark.

Run completion ("did every turn finish?") is deliberately separate from quality
acceptance ("were the answers good enough?"), so a finished-but-poor run can no
longer exit successfully.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

EXIT_OK = 0
EXIT_INCOMPLETE = 1
EXIT_QUALITY_FAILED = 3


@dataclass(frozen=True)
class Thresholds:
    min_route_accuracy: float = 0.90
    min_response_accuracy: float = 0.80
    min_context_accuracy: float = 0.80
    max_errors: int = 0


def ratio(numerator: int, denominator: int) -> float | None:
    """Return a 4-place ratio, or None (reported as N/A) when nothing was measured."""
    return round(numerator / denominator, 4) if denominator else None


def history_available(turn: dict[str, Any]) -> bool:
    observation = turn.get("context_observation") or {}
    recent = observation.get("recent_message_count") or 0
    return bool(recent > 0 or observation.get("reference_detected"))


def context_success(turn: dict[str, Any]) -> bool:
    """A context-dependent turn succeeds only when history reached the specialist AND the
    task-specific answer check (expected phrases/numbers/code tokens) passed."""
    return history_available(turn) and bool((turn.get("assessment") or {}).get("passed"))


def evaluate_acceptance(summary: dict[str, Any], thresholds: Thresholds) -> dict[str, Any]:
    """Return {"run_completed", "quality_passed", "failures"} for a benchmark summary."""
    failures: list[str] = []
    run_completed = summary.get("missing_turns", 1) == 0 and summary.get("turn_count", 0) > 0
    if not run_completed:
        failures.append(f"{summary.get('missing_turns', '?')} turn(s) did not complete")

    def check_min(name: str, label: str, minimum: float) -> None:
        value = summary.get(name)
        if value is None:
            failures.append(f"{label} was not measured (no eligible turns)")
        elif value < minimum:
            failures.append(f"{label} {value:.2%} is below the {minimum:.2%} threshold")

    check_min("route_accuracy", "route accuracy", thresholds.min_route_accuracy)
    check_min(
        "response_check_accuracy", "response check accuracy", thresholds.min_response_accuracy
    )
    if summary.get("context_reference_turns", 0):
        check_min(
            "context_reference_accuracy", "context accuracy", thresholds.min_context_accuracy
        )
    if summary.get("errors", 0) > thresholds.max_errors:
        failures.append(
            f"{summary['errors']} stream error(s) exceed the allowed {thresholds.max_errors}"
        )
    chats = summary.get("chat_count", 0)
    if summary.get("final_checks_passed", 0) < chats:
        passed = summary.get("final_checks_passed", 0)
        failures.append(f"final checks passed for {passed}/{chats} chats")
    return {"run_completed": run_completed, "quality_passed": not failures, "failures": failures}


def exit_code(acceptance: dict[str, Any]) -> int:
    if not acceptance["run_completed"]:
        return EXIT_INCOMPLETE
    return EXIT_OK if acceptance["quality_passed"] else EXIT_QUALITY_FAILED
