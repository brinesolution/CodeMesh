from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from evaluation.compare_context_reliability import (
    load_report,
    validate_report_shapes,
)
from evaluation.compare_context_reliability import (
    main as compare_context_main,
)
from evaluation.run_latency_eval import summarize_samples, validate_sampling
from evaluation.run_routing_eval import (
    load_routing_dataset,
    summarize_routes,
    validate_routing_cases,
)
from evaluation.run_routing_eval import (
    main as routing_eval_main,
)

VALID_CANDIDATE_SUMMARY: dict[str, object] = {
    "route_accuracy": 0.9,
    "complete_turns": 10,
    "missing_turns": 0,
    "context_reference_accuracy": 1.0,
    "errors": 0,
}


def test_latency_sampling_rejects_nonpositive_rounds_and_negative_warmups() -> None:
    with pytest.raises(ValueError, match="rounds must be at least 1"):
        validate_sampling(rounds=0, warmup=0)
    with pytest.raises(ValueError, match="warmup must be non-negative"):
        validate_sampling(rounds=2, warmup=-1)


def test_latency_summary_excludes_warmups_and_reports_sample_count_and_percentiles() -> None:
    summary = summarize_samples([999, 10, 20, 30], warmup=1)
    assert summary == {
        "count": 3,
        "warmup_count": 1,
        "mean_ms": 20.0,
        "min_ms": 10.0,
        "max_ms": 30.0,
        "p50_ms": 20.0,
        "p90_ms": 30.0,
    }


def test_latency_summary_handles_percentile_boundaries() -> None:
    assert summarize_samples([5], warmup=0)["p50_ms"] == 5
    assert summarize_samples([5], warmup=0)["p90_ms"] == 5


def test_route_metrics_separate_primary_and_fallback_correctness() -> None:
    rows = [
        {"expected": "coding", "predicted": "coding", "fallback": False},
        {"expected": "stem", "predicted": "coding", "fallback": False},
        {"expected": "conversation", "predicted": "conversation", "fallback": True},
    ]
    result = summarize_routes(rows)
    assert result["primary_route_accuracy"] == 0.5
    assert result["primary_route_cases"] == 2
    assert result["final_accuracy"] == pytest.approx(2 / 3, abs=0.0001)
    assert result["fallback_rate"] == pytest.approx(1 / 3, abs=0.0001)


def test_comparison_report_loader_has_explicit_missing_and_malformed_errors(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="does not exist"):
        load_report(tmp_path / "missing.json", label="baseline")
    malformed = tmp_path / "malformed.json"
    malformed.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="valid JSON"):
        load_report(malformed, label="candidate")
    valid = tmp_path / "report.json"
    valid.write_text(json.dumps({"summary": {}}), encoding="utf-8")
    assert load_report(valid, label="baseline") == {"summary": {}}
    with pytest.raises(ValueError, match="chats array"):
        validate_report_shapes({"summary": {}}, {"summary": {}})
    with pytest.raises(ValueError, match="summary object"):
        validate_report_shapes({"chats": []}, {"summary": []})


def test_comparison_rejects_malformed_nested_baseline_and_candidate_metrics() -> None:
    with pytest.raises(ValueError, match="chat 1 must be an object"):
        validate_report_shapes({"chats": [None]}, {"summary": {}})
    with pytest.raises(ValueError, match="route_accuracy must be numeric"):
        bad_summary = {**VALID_CANDIDATE_SUMMARY, "route_accuracy": "bad"}
        validate_report_shapes(
            {"chats": []}, {"summary": bad_summary}
        )


@pytest.mark.parametrize(
    "missing_metric",
    [
        "route_accuracy",
        "complete_turns",
        "missing_turns",
        "context_reference_accuracy",
        "errors",
    ],
)
def test_comparison_requires_every_candidate_delta_metric(missing_metric: str) -> None:
    summary = dict(VALID_CANDIDATE_SUMMARY)
    del summary[missing_metric]
    with pytest.raises(ValueError, match=missing_metric):
        validate_report_shapes({"chats": []}, {"summary": summary})


def test_comparison_cli_rejects_missing_candidate_delta_metric(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    baseline_path = tmp_path / "baseline.json"
    candidate_path = tmp_path / "candidate.json"
    baseline_path.write_text(json.dumps({"chats": []}), encoding="utf-8")
    summary = dict(VALID_CANDIDATE_SUMMARY)
    del summary["errors"]
    candidate_path.write_text(json.dumps({"summary": summary}), encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compare_context_reliability.py",
            "--baseline", str(baseline_path),
            "--candidate", str(candidate_path),
        ],
    )

    with pytest.raises(SystemExit) as result:
        compare_context_main()

    assert result.value.code == 2
    stderr = capsys.readouterr().err
    assert "missing required metric errors" in stderr
    assert "Traceback" not in stderr


def test_routing_dataset_rows_require_valid_fields_and_report_path_and_row() -> None:
    dataset_path = Path("cases.json")
    valid = {"id": "case-1", "prompt": "Explain gravity.", "expected": "stem"}
    assert validate_routing_cases([valid], path=dataset_path) == [valid]
    with pytest.raises(ValueError, match=r"cases\.json row 2.*prompt"):
        validate_routing_cases([valid, {"id": "case-2", "expected": "stem"}], path=dataset_path)
    with pytest.raises(ValueError, match=r"cases\.json row 1.*expected"):
        validate_routing_cases(
            [{"id": "case-1", "prompt": "hello", "expected": 2}], path=dataset_path
        )
    with pytest.raises(ValueError, match=r"cases\.json row 1.*id"):
        validate_routing_cases(
            [{"id": 3, "prompt": "hello", "expected": "stem"}], path=dataset_path
        )


@pytest.mark.parametrize("contents", [b"\xff", b"not-json"])
def test_routing_dataset_loader_reports_path_for_utf8_and_json_errors(
    tmp_path: Path, contents: bytes
) -> None:
    dataset_path = tmp_path / "broken.json"
    dataset_path.write_bytes(contents)
    with pytest.raises(ValueError, match="broken.json"):
        load_routing_dataset(dataset_path)


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        (b'[{"id":"ok","prompt":"hello","expected":"stem"},{}]', "row 2"),
        (b"\xff", "UTF-8"),
    ],
)
def test_routing_cli_reports_malformed_dataset_before_api_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    contents: bytes,
    message: str,
) -> None:
    dataset_path = tmp_path / "cases.json"
    dataset_path.write_bytes(contents)
    monkeypatch.setattr(
        sys,
        "argv",
        ["run_routing_eval.py", "--dataset", str(dataset_path), "--limit", "1"],
    )

    with pytest.raises(SystemExit) as result:
        routing_eval_main()

    assert result.value.code == 2
    stderr = capsys.readouterr().err
    assert str(dataset_path) in stderr
    assert message in stderr
    assert "Traceback" not in stderr


@pytest.mark.parametrize(
    ("baseline", "candidate", "message"),
    [
        ({"chats": [None]}, {"summary": {}}, "Baseline chat 1 must be an object"),
        (
            {"chats": []},
            {"summary": {**VALID_CANDIDATE_SUMMARY, "route_accuracy": "bad"}},
            "route_accuracy",
        ),
    ],
)
def test_comparison_cli_reports_bad_report_shapes_without_tracebacks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    baseline: dict[str, object],
    candidate: dict[str, object],
    message: str,
) -> None:
    baseline_path = tmp_path / "baseline.json"
    candidate_path = tmp_path / "candidate.json"
    baseline_path.write_text(json.dumps(baseline), encoding="utf-8")
    candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compare_context_reliability.py",
            "--baseline", str(baseline_path),
            "--candidate", str(candidate_path),
        ],
    )

    with pytest.raises(SystemExit) as result:
        compare_context_main()

    assert result.value.code == 2
    stderr = capsys.readouterr().err
    assert message in stderr
    assert "Traceback" not in stderr


def test_heldout_routing_cases_are_disjoint_from_default_cases() -> None:
    root = Path(__file__).parent
    training = json.loads((root / "routing_cases.json").read_text(encoding="utf-8"))
    heldout = json.loads((root / "routing_heldout_cases.json").read_text(encoding="utf-8"))
    train_ids = {case["id"] for case in training}
    heldout_ids = {case["id"] for case in heldout}
    train_prompts = {case["prompt"] for case in training}
    heldout_prompts = {case["prompt"] for case in heldout}
    assert heldout_ids
    assert train_ids.isdisjoint(heldout_ids)
    assert train_prompts.isdisjoint(heldout_prompts)
    assert load_routing_dataset(root / "routing_cases.json")
    assert load_routing_dataset(root / "routing_heldout_cases.json")


def test_cases_inside_a_chat_carry_the_chat_and_do_not_reuse_tuned_prompts() -> None:
    root = Path(__file__).parent
    cases = load_routing_dataset(root / "routing_inchat_cases.json")
    tuned = {case["prompt"] for case in load_routing_dataset(root / "routing_cases.json")}
    assert len(cases) >= 40
    assert tuned.isdisjoint(case["prompt"] for case in cases)
    for case in cases:
        assert [item["role"] for item in case["recent"]] == ["user", "assistant"]
        assert case["previous_expert"] in {"conversation", "stem", "coding"}


def test_heldout_stem_cases_do_not_reuse_known_training_patterns() -> None:
    root = Path(__file__).parent
    heldout = json.loads((root / "routing_heldout_cases.json").read_text(encoding="utf-8"))
    stem_prompts = [case["prompt"].lower() for case in heldout if case["expected"] == "stem"]
    assert len(stem_prompts) >= 3
    assert all("average speed" not in prompt for prompt in stem_prompts)
    banned = ("resistor", "ohm", "voltage", "current")
    assert all(not any(term in prompt for term in banned) for prompt in stem_prompts)
