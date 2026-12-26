from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

try:
    from .semantic_checks import percentile
except ImportError:
    from semantic_checks import percentile

import httpx

PROMPTS = {
    "conversation": "Explain cloud computing in two sentences.",
    "stem": "A 5 kg mass has a force of 20 N. Find acceleration.",
    "coding": "Write a Python function that returns the larger of two integers.",
}


def validate_sampling(*, rounds: int, warmup: int) -> None:
    if rounds < 1:
        raise ValueError("rounds must be at least 1")
    if warmup < 0:
        raise ValueError("warmup must be non-negative")


def summarize_samples(values: list[float], *, warmup: int) -> dict[str, int | float]:
    measured = values[warmup:]
    if not measured:
        raise ValueError("at least one measured sample is required")
    return {
        "count": len(measured),
        "warmup_count": warmup,
        "mean_ms": round(statistics.mean(measured), 2),
        "min_ms": round(min(measured), 2),
        "max_ms": round(max(measured), 2),
        "p50_ms": percentile(measured, 0.50),
        "p90_ms": percentile(measured, 0.90),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Measure local CodeMesh route and specialist latency."
    )
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--warmup", type=int, default=1, help="Unmeasured rounds per specialist")
    parser.add_argument("--output", default="evaluation/reports/latency_phase15.json")
    args = parser.parse_args()
    try:
        validate_sampling(rounds=args.rounds, warmup=args.warmup)
    except ValueError as exc:
        parser.error(str(exc))
    measurements: list[dict[str, object]] = []
    warmup_measurements: list[dict[str, object]] = []
    with httpx.Client(base_url=args.api, timeout=240.0) as client:
        for round_number in range(1, args.warmup + args.rounds + 1):
            for expert, prompt in PROMPTS.items():
                before = client.get("/api/v1/system").json()
                started = time.perf_counter()
                response = client.post("/api/v1/chat", json={"message": prompt, "mode": expert})
                elapsed = round((time.perf_counter() - started) * 1000, 2)
                response.raise_for_status()
                payload = response.json()
                after = client.get("/api/v1/system").json()
                row = {
                    "round": round_number,
                    "expert": expert,
                    "elapsed_ms": elapsed,
                    "sample_type": "warmup" if round_number <= args.warmup else "measured",
                    "route": payload.get("route"),
                    "metrics": payload.get("metrics"),
                    "before": before,
                    "after": after,
                }
                if round_number > args.warmup:
                    measurements.append(row)
                    print(f"round {round_number - args.warmup} {expert}: {elapsed:.0f} ms")
                else:
                    warmup_measurements.append(row)
                    print(f"warm-up {round_number} {expert}: {elapsed:.0f} ms (excluded)")
    grouped = {
        expert: [
            float(row["elapsed_ms"])
            for row in [*warmup_measurements, *measurements]
            if row["expert"] == expert
        ]
        for expert in PROMPTS
    }
    metric_values = {
        name: [
            float(row["metrics"].get(name) or 0)
            for row in measurements
            if row.get("metrics")
        ]
        for name in (
            "route_latency_ms",
            "generation_latency_ms",
            "model_switch_latency_ms",
            "total_latency_ms",
        )
    }
    snapshots = [row["after"] for row in measurements if row.get("after")]
    report = {
        "sampling": {
            "measured_rounds": args.rounds,
            "warmup_rounds_per_specialist": args.warmup,
            "measured_samples_per_specialist": args.rounds,
            "warmup_samples_excluded_per_specialist": args.warmup,
        },
        "warmup_measurements": warmup_measurements,
        "measurements": measurements,
        "summary": {
            expert: summarize_samples(values, warmup=args.warmup)
            for expert, values in grouped.items()
        },
        "metric_summary": {
            name: {
                "count": len(values),
                "p50_ms": percentile(values, 0.50),
                "p90_ms": percentile(values, 0.90),
                "max_ms": round(max(values), 2) if values else 0,
            }
            for name, values in metric_values.items()
        },
        "resource_observations": {
            "ram_used_bytes_max": max(
                (snapshot.get("ram_used_bytes") or 0 for snapshot in snapshots),
                default=0,
            ),
            "vram_used_bytes_max": max(
                (snapshot.get("vram_used_bytes") or 0 for snapshot in snapshots),
                default=0,
            ),
            "gpu_utilization_percent_max": max(
                (snapshot.get("gpu_utilization_percent") or 0 for snapshot in snapshots),
                default=0,
            ),
            "active_models_observed": sorted(
                {
                    snapshot.get("active_model")
                    for snapshot in snapshots
                    if snapshot.get("active_model")
                }
            ),
        },
        "timeout_observations": {
            "over_10_seconds": sum(float(row["elapsed_ms"]) > 10000 for row in measurements),
            "over_30_seconds": sum(float(row["elapsed_ms"]) > 30000 for row in measurements),
            "over_120_seconds": sum(float(row["elapsed_ms"]) > 120000 for row in measurements),
        },
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
