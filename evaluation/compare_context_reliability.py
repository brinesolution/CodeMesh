"""Compare explicit baseline and candidate context reliability reports."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def route_matches(expected: str, actual: str | None) -> bool:
    return actual is not None and actual in expected.split("|")


def load_report(path: Path, *, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise ValueError(f"{label} report does not exist: {path}")
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} report must be readable valid JSON: {path} ({exc})") from exc
    if not isinstance(report, dict):
        raise ValueError(f"{label} report must contain a JSON object: {path}")
    return report


def validate_report_shapes(baseline: dict[str, Any], candidate: dict[str, Any]) -> None:
    chats = baseline.get("chats")
    if not isinstance(chats, list):
        raise ValueError("Baseline report must contain a chats array")
    for chat_index, chat in enumerate(chats, start=1):
        if not isinstance(chat, dict):
            raise ValueError(f"Baseline chat {chat_index} must be an object")
        turns = chat.get("turns", [])
        if not isinstance(turns, list):
            raise ValueError(f"Baseline chat {chat_index} turns must be an array")
        for turn_index, turn in enumerate(turns, start=1):
            _validate_baseline_turn(turn, chat_index=chat_index, turn_index=turn_index)

    summary = candidate.get("summary")
    if not isinstance(summary, dict):
        raise ValueError("Candidate report must contain a summary object")
    required_metrics = (
        "route_accuracy",
        "complete_turns",
        "missing_turns",
        "context_reference_accuracy",
        "errors",
    )
    for name in required_metrics:
        if name not in summary:
            raise ValueError(f"Candidate summary is missing required metric {name}")
    for name in ("route_accuracy", "context_reference_accuracy"):
        value = summary[name]
        if name == "context_reference_accuracy" and value is None:
            continue  # N/A: the candidate had no context-dependent turns
        if not _is_finite_number(value) or not 0 <= value <= 1:
            raise ValueError(f"Candidate summary {name} must be numeric between 0 and 1")
    for name in ("complete_turns", "missing_turns", "errors"):
        value = summary[name]
        if not _is_finite_number(value) or int(value) != value or value < 0:
            raise ValueError(f"Candidate summary {name} must be a non-negative integer")


def _is_finite_number(value: object) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _validate_baseline_turn(turn: object, *, chat_index: int, turn_index: int) -> None:
    """Every field that feeds a metric is required, so a truncated report cannot pass as a
    legitimate low-scoring baseline."""
    prefix = f"Baseline chat {chat_index} turn {turn_index}"
    if not isinstance(turn, dict):
        raise ValueError(f"{prefix} must be an object")
    for name in ("streaming", "actual", "expected", "assessment"):
        if not isinstance(turn.get(name), dict):
            raise ValueError(f"{prefix} must contain an object field {name}")
    if not isinstance(turn["streaming"].get("completed_normally"), bool):
        raise ValueError(f"{prefix} streaming.completed_normally must be a boolean")
    actual = turn["actual"]
    if not isinstance(actual.get("assistant_output"), str):
        raise ValueError(f"{prefix} actual.assistant_output must be a string")
    if "route" not in actual or not (actual["route"] is None or isinstance(actual["route"], str)):
        raise ValueError(f"{prefix} actual.route must be a string or null")
    if not isinstance(turn["expected"].get("route"), str):
        raise ValueError(f"{prefix} expected.route must be a string")
    if not isinstance(turn["assessment"].get("status"), str):
        raise ValueError(f"{prefix} assessment.status must be a string")
    if turn["expected"].get("context_requirements"):
        observation = turn.get("context_observation")
        key = "referenced_required_prior_information"
        # null = not observed (e.g. the stream failed); it counts as not-successful.
        if not isinstance(observation, dict) or key not in observation or not (
            observation[key] is None or isinstance(observation[key], bool)
        ):
            raise ValueError(
                f"{prefix} context_observation.{key} must be a boolean or null "
                "when expected.context_requirements is set"
            )


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def baseline_metrics(report: dict[str, Any]) -> dict[str, Any]:
    """Metrics for a validated baseline. Ratios with an empty denominator are None (N/A)."""
    turns = [turn for chat in report["chats"] for turn in chat.get("turns", [])]
    complete = [
        turn
        for turn in turns
        if turn["streaming"]["completed_normally"] and turn["actual"]["assistant_output"].strip()
    ]
    route_correct = sum(
        route_matches(turn["expected"]["route"], turn["actual"]["route"]) for turn in turns
    )
    context_expected = [turn for turn in turns if turn["expected"].get("context_requirements")]
    context_success = sum(
        turn["context_observation"]["referenced_required_prior_information"] is True
        for turn in context_expected
    )
    return {
        "chat_count": len(report["chats"]),
        "turn_count": len(turns),
        "complete_turns": len(complete),
        "missing_turns": len(turns) - len(complete),
        "route_correct": route_correct,
        "route_accuracy": _ratio(route_correct, len(turns)),
        "context_reference_turns": len(context_expected),
        "context_reference_success": context_success,
        "context_reference_accuracy": _ratio(context_success, len(context_expected)),
        "errors": sum(1 for turn in turns if turn["assessment"]["status"] == "ERROR"),
    }


def _delta(candidate: object, baseline: object, *, digits: int | None = 4) -> float | int | None:
    """Candidate minus baseline; None (N/A) when either side was not measured."""
    if candidate is None or baseline is None:
        return None
    difference = float(candidate) - float(baseline)
    return round(difference, digits) if digits is not None else int(difference)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help="Path to baseline report JSON")
    parser.add_argument(
        "--candidate", "--postfix", dest="candidate", type=Path, required=True,
        help="Path to candidate report JSON (legacy alias: --postfix)",
    )
    parser.add_argument(
        "--output", type=Path, default=ROOT / "reports" / "context_reliability_comparison.json"
    )
    args = parser.parse_args()
    try:
        baseline = load_report(args.baseline, label="Baseline")
        candidate = load_report(args.candidate, label="Candidate")
    except ValueError as exc:
        parser.error(str(exc))
    try:
        validate_report_shapes(baseline, candidate)
    except ValueError as exc:
        parser.error(f"{exc}: baseline={args.baseline}; candidate={args.candidate}")
    candidate_summary = candidate["summary"]
    baseline_summary = baseline_metrics(baseline)
    if baseline_summary["turn_count"] == 0:
        parser.error(f"Baseline report contains no turns to compare: {args.baseline}")
    comparison = {
        "baseline": {
            "path": str(args.baseline),
            "sha256": sha256(args.baseline),
            "metrics": baseline_summary,
        },
        "candidate": {
            "path": str(args.candidate),
            "sha256": sha256(args.candidate),
            "metrics": candidate_summary,
        },
        "delta": {
            "route_accuracy": _delta(
                candidate_summary["route_accuracy"], baseline_summary["route_accuracy"]
            ),
            "complete_turns": _delta(
                candidate_summary["complete_turns"], baseline_summary["complete_turns"], digits=None
            ),
            "missing_turns": _delta(
                candidate_summary["missing_turns"], baseline_summary["missing_turns"], digits=None
            ),
            "context_reference_accuracy": _delta(
                candidate_summary["context_reference_accuracy"],
                baseline_summary["context_reference_accuracy"],
            ),
            "errors": _delta(candidate_summary["errors"], baseline_summary["errors"], digits=None),
        },
        "notes": "A null value means the metric was not measured (no eligible turns) - N/A.",
        "baseline_preserved_for_comparison": True,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(comparison, indent=2), encoding="utf-8")
    print(json.dumps(comparison, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
