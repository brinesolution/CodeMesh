# Evaluation

These scripts provide reproducible route accuracy, latency, context comparison, and classroom prompt checks. The routing and latency scripts call a live local CodeMesh API; comparison, semantic checks, and dataset checks can run offline. Reports are local artifacts and are not committed by default.

## Routing

The default dataset is `routing_cases.json`. The rules and the router prompt were developed with it, so its score is not a measure of everyday accuracy.

The separate `routing_heldout_cases.json` contains 73 everyday prompts that nothing may be tuned against. It was committed before the December 2026 routing work, so it could judge that work fairly. Look only at its total score, not at which prompts failed: once a rule or an example is written because of a held-out prompt, that prompt no longer measures anything and has to be replaced. Run exactly one dataset per invocation.

`routing_inchat_cases.json` contains 40 messages that arrive inside a chat, half of them follow-ups ("Do the same in Bash.") and half new subjects. It follows the same rule: nothing may be tuned against it.

Measured live on 2026-12-26 with the default router `qwen3:0.6b`:

| Dataset | Before | After |
| --- | --- | --- |
| Tuned (120) | 119 | 109 |
| Ambiguous words such as "dress code" and "peer pressure" (60, used for development) | 26 | 53 |
| Held-out (73) | 54 | 60 |
| Inside a chat, held-out (40) | 33 | 33 |
| Turns of the five-chat benchmark (75, used for development) | 61 | 69 |

The first three rows compare the rules before and after the December work. The last two compare showing the router every earlier message with showing them only for follow-ups.

The tuned score fell because phrases copied from the benchmark were removed from the rules. The held-out rows say most about everyday use. Expect the numbers to move by two or three prompts between runs.

```powershell
python evaluation/run_routing_eval.py --api http://127.0.0.1:8000 --dataset evaluation/routing_cases.json --output evaluation/reports/routing_default.json
python evaluation/run_routing_eval.py --api http://127.0.0.1:8000 --dataset evaluation/routing_heldout_cases.json --output evaluation/reports/routing_heldout.json
python evaluation/run_routing_eval.py --api http://127.0.0.1:8000 --dataset evaluation/routing_inchat_cases.json --output evaluation/reports/routing_inchat.json --min-accuracy 0.75
```

The runner exits with an error when `final_accuracy` is below `--min-accuracy` (default 0.85).

`primary_route_accuracy` is accuracy among responses where the router API says no fallback changed the route (`primary_route_cases` is its denominator). `final_accuracy` is accuracy across every case after any fallback, and `fallback_rate` is the share marked as fallback. The current API does not expose the model's pre-guardrail choice for overridden cases, so those are excluded from the primary-route denominator. The legacy `accuracy` field aliases `final_accuracy`.

## Latency

`--rounds` counts measured rounds and must be at least one. `--warmup` counts separately executed rounds per specialist and defaults to one; warm-ups are emitted in `warmup_measurements` and excluded from all latency summaries. Each specialist summary includes measured `count`, excluded `warmup_count`, mean, minimum, maximum, p50, and p90. Percentiles use nearest-rank over measured samples only, so a one-sample run reports that sample for both p50 and p90.

```powershell
python evaluation/run_latency_eval.py --api http://127.0.0.1:8000 --warmup 1 --rounds 5 --output evaluation/reports/latency.json
```

## Comparing context reports from a clean clone

The comparison script requires explicit `--baseline` and `--candidate` JSON report paths. It does not rely on ignored or machine-local default reports. Generate a baseline report from the baseline revision and a candidate report from the revision being evaluated, using the same API/model configuration and the same conversation inputs. The postfix runner accepts explicit output paths:

```powershell
python evaluation/run_five_chat_postfix.py --help
python evaluation/run_five_chat_postfix.py --output evaluation/reports/context-baseline.json
# Repeat from the candidate revision, saving as evaluation/reports/context-candidate.json.
python evaluation/compare_context_reliability.py --baseline evaluation/reports/context-baseline.json --candidate evaluation/reports/context-candidate.json --output evaluation/reports/context-comparison.json
```

Keep both reports outside the worktree or copy them into `evaluation/reports/` before comparing. Missing paths and unreadable, malformed, or non-object JSON inputs produce a command-line error naming the input. Candidate summaries must include `route_accuracy`, `complete_turns`, `missing_turns`, `context_reference_accuracy`, and `errors` with valid values; incomplete reports are rejected instead of treating absent values as zero.

Baselines are validated just as strictly: a baseline must contain at least one turn, and every turn must carry the fields the metrics use (`streaming.completed_normally`, `actual.assistant_output`, `actual.route`, `expected.route`, `assessment.status`, and `context_observation.referenced_required_prior_information` when `expected.context_requirements` is set; `null` means "not observed" and counts as unsuccessful). A truncated baseline therefore fails with a clear error instead of scoring as 0%. Ratios with no eligible turns (for example context accuracy when no turn needs context) are reported as `null` (N/A) and their deltas are `null`, never a vacuous 100%.

## Benchmark acceptance

`run_five_chat_postfix.py` separates *run completion* from *quality acceptance*. A context-dependent turn counts as a success only when earlier history reached the specialist **and** the turn's task-specific answer check (expected phrases, numbers, or code tokens) passed. After the run it writes an `acceptance` block (`run_completed`, `quality_passed`, `failures`) and exits `0` (accepted), `1` (some turns did not complete), or `3` (completed but a quality gate failed). Gates are configurable: `--min-route-accuracy` (0.90), `--min-response-accuracy` (0.80), `--min-context-accuracy` (0.80), `--max-errors` (0), and every chat must pass its final checks.

## Offline checks

```powershell
uv run pytest evaluation -q
uv run ruff check evaluation
```

`evaluation/ruff.toml` extends the backend lint rules, so the same command gives the same result from any directory and in CI (the `Evaluation (offline)` job).
