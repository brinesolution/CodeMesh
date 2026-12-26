from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import Counter, defaultdict
from collections.abc import Mapping
from pathlib import Path

import httpx

VALID_EXPERTS = {"conversation", "stem", "coding"}


def validate_routing_cases(cases: object, *, path: Path) -> list[dict[str, object]]:
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"{path}: expected a non-empty JSON array")
    validated: list[dict[str, object]] = []
    seen_ids: set[str] = set()
    for index, case in enumerate(cases, start=1):
        if not isinstance(case, Mapping):
            raise ValueError(f"{path} row {index}: expected a JSON object")
        case_id = case.get("id")
        prompt = case.get("prompt")
        expected = case.get("expected")
        if not isinstance(case_id, str) or not case_id.strip():
            raise ValueError(f"{path} row {index}: id must be a non-empty string")
        if case_id in seen_ids:
            raise ValueError(f"{path} row {index}: duplicate id {case_id!r}")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError(f"{path} row {index}: prompt must be a non-empty string")
        if not isinstance(expected, str) or expected not in VALID_EXPERTS:
            raise ValueError(
                f"{path} row {index}: expected must be one of {sorted(VALID_EXPERTS)}"
            )
        seen_ids.add(case_id)
        validated.append(dict(case))
    return validated


def load_routing_dataset(path: Path) -> list[dict[str, object]]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"could not read routing dataset {path} as UTF-8: {exc}") from exc
    try:
        cases = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"routing dataset {path} is not valid JSON: {exc}") from exc
    return validate_routing_cases(cases, path=path)


def summarize_routes(rows: list[dict[str, object]]) -> dict[str, object]:
    total = len(rows)
    primary_rows = [row for row in rows if not bool(row["fallback"])]

    def is_correct(row: dict[str, object]) -> bool:
        return row.get("predicted") == row.get("expected")

    correct = sum(is_correct(row) for row in rows)
    primary_correct = sum(is_correct(row) for row in primary_rows)
    return {
        "cases": total,
        "correct": correct,
        "final_accuracy": round(correct / total, 4) if total else 0,
        "primary_route_cases": len(primary_rows),
        "primary_route_correct": primary_correct,
        "primary_route_accuracy": round(primary_correct / len(primary_rows), 4)
        if primary_rows
        else 0,
        "fallback_rate": round(sum(bool(row["fallback"]) for row in rows) / total, 4)
        if total
        else 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate CodeMesh routing against labeled cases.")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path(__file__).with_name("routing_cases.json"),
        help="One labeled dataset to evaluate (for example routing_heldout_cases.json or "
        "routing_inchat_cases.json)",
    )
    parser.add_argument("--min-accuracy", type=float, default=0.85)
    parser.add_argument("--output", default="evaluation/reports/routing_latest.json")
    args = parser.parse_args()
    try:
        cases = load_routing_dataset(args.dataset)
    except ValueError as exc:
        parser.error(str(exc))
    if args.limit:
        if args.limit < 0:
            parser.error("--limit must be non-negative")
        cases = cases[: args.limit]
    if not cases:
        parser.error("the selected routing dataset contains no cases")
    rows: list[dict[str, object]] = []
    with httpx.Client(base_url=args.api, timeout=180.0) as client:
        for index, case in enumerate(cases, start=1):
            started = time.perf_counter()
            try:
                response = client.post(
                    "/api/v1/route",
                    json={
                        "message": case["prompt"],
                        "recent": case.get("recent", []),
                        "previous_expert": case.get("previous_expert"),
                    },
                )
                response.raise_for_status()
                payload = response.json()
                predicted = payload.get("expert")
                error = None
            except Exception as exc:  # preserve a row so failures are measurable
                predicted = None
                payload = {}
                error = str(exc)
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            rows.append(
                {
                    **case,
                    "predicted": predicted,
                    "correct": predicted == case["expected"],
                    "latency_ms": elapsed,
                    "error": error,
                    "fallback": payload.get("routing_fallback", False),
                }
            )
            print(f"{index:03d}/{len(cases)} {case['id']} -> {predicted} ({elapsed:.0f} ms)")
    metrics = summarize_routes(rows)
    by_class: dict[str, dict[str, int]] = defaultdict(lambda: {"correct": 0, "total": 0})
    confusion: Counter[tuple[str, str]] = Counter()
    for row in rows:
        expected = str(row["expected"])
        predicted = str(row["predicted"])
        by_class[expected]["total"] += 1
        by_class[expected]["correct"] += int(bool(row["correct"]))
        confusion[(expected, predicted)] += 1
    report = {
        "dataset": str(args.dataset),
        **metrics,
        # Retain the old key for consumers while defining it as final accuracy.
        "accuracy": metrics["final_accuracy"],
        "average_latency_ms": round(statistics.mean(float(row["latency_ms"]) for row in rows), 2)
        if rows
        else 0,
        "per_class": {
            key: {**value, "accuracy": round(value["correct"] / value["total"], 4)}
            for key, value in by_class.items()
        },
        "confusion": {
            f"{expected}->{predicted}": count
            for (expected, predicted), count in sorted(confusion.items())
        },
        "rows": rows,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                key: report[key]
                for key in (
                    "cases",
                    "primary_route_cases",
                    "primary_route_correct",
                    "primary_route_accuracy",
                    "correct",
                    "final_accuracy",
                    "average_latency_ms",
                    "fallback_rate",
                )
            },
            indent=2,
        )
    )
    return 0 if report["final_accuracy"] >= args.min_accuracy else 1


if __name__ == "__main__":
    raise SystemExit(main())
