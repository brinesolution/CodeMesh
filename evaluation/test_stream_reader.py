from __future__ import annotations

import json

from evaluation.run_five_chat_postfix import read_answer


def line(event_type: str, **data: object) -> str:
    return json.dumps({"type": event_type, "data": data})


def test_reads_a_plain_streamed_answer() -> None:
    result = read_answer(
        [
            line("route", expert="stem"),
            line("token", text="The answer "),
            "",
            line("heartbeat"),
            line("token", text="is 4. "),
            line("metrics", total_latency_ms=12),
            line("done"),
        ]
    )

    assert result == {
        "assistant_output": "The answer is 4.",
        "route": {"expert": "stem"},
        "metrics": {"total_latency_ms": 12},
        "stream_completed": True,
        "raw_errors": [],
    }


def test_a_repaired_answer_replaces_the_text_that_was_streamed_first() -> None:
    result = read_answer(
        [
            line("token", text="12 * 4 = 40"),
            line("replace", text="12 * 4 = 48"),
            line("done", route={"expert": "stem"}, metrics={"total_latency_ms": 9}),
        ]
    )

    assert result["assistant_output"] == "12 * 4 = 48"
    assert result["route"] == {"expert": "stem"}
    assert result["metrics"] == {"total_latency_ms": 9}


def test_errors_and_cut_off_streams_are_reported() -> None:
    result = read_answer(
        [line("token", text="Half"), line("error", code="OLLAMA_DOWN"), '{"type": "tok']
    )

    assert result["assistant_output"] == "Half"
    assert result["stream_completed"] is False
    assert [error["code"] for error in result["raw_errors"]] == ["OLLAMA_DOWN", "BAD_STREAM_LINE"]
