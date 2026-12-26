| Area | Command/check | Status |
|---|---|---|
| Backend unit/integration/failure | `.\scripts\test.ps1` | passing: 190 passed, 5 live deselected, MyPy clean (runs backend, evaluation, and frontend stages and fails on any nonzero exit) |
| Backend lint | `uv run ruff check app tests` | passing |
| Frontend typecheck/build | `npm run typecheck; npm run build` | passing |
| Frontend tests | `npm test` | passing: 50 tests in 17 files (includes graph layout overlap, Context Mesh request ownership, telemetry drawer keyboard, and bootstrap failure recovery) |
| Model configuration | `/api/v1/models`; Models tab; assignment and reset flow | passing: 14 live Ollama models discovered; all four role selectors updated; defaults restored to exact assignments |
| Live models | `scripts/verify-models.ps1`; `uv run pytest -m live -q` | passing: 4 installed, 5 live tests |
| Classroom prompts | `docs/DEMO.md` prompts through `/api/v1/chat` | passing: 6/6, exact specialist models (Conversation 2/2, STEM 2/2, Coding 2/2) |
| Routing | `python evaluation/run_routing_eval.py --api http://127.0.0.1:8000 --dataset evaluation/routing_cases.json --output evaluation/reports/routing_default.json`; run separately with `routing_heldout_cases.json` | Live evaluation; reports primary-route accuracy on non-fallback cases, final accuracy across all cases, and fallback rate. Held-out dataset is disjoint and never combined automatically. |
| Performance | `python evaluation/run_latency_eval.py --api http://127.0.0.1:8000 --warmup 1 --rounds 5 --output evaluation/reports/latency.json` | Live evaluation; one excluded warm-up round and five measured rounds per specialist; measured sample counts and nearest-rank p50/p90 exclude warm-ups. |
| Evaluation offline checks | `uv run pytest evaluation -q`; `uv run ruff check evaluation` | passing: 42 tests. Covers semantic helpers, strict baseline/candidate validation with N/A ratios, benchmark acceptance gates and exit codes, latency sampling/percentiles, route/fallback metrics, and held-out set disjointness. Runs in CI. |
| Script safety | `.\scripts\selftest.ps1` | passing offline: reused-PID records are left untouched, matching records are stopped, native failures propagate. Runs on Windows in CI. |
| Context report comparison | Generate baseline and candidate with `evaluation/run_five_chat_postfix.py --output <report.json>`, then `python evaluation/compare_context_reliability.py --baseline <baseline.json> --candidate <candidate.json> --output <comparison.json>` | Explicit inputs required; clean-clone steps and report portability are documented in `evaluation/README.md`. |
| Browser | Playwright fixed-shell checks at 1920x1080, 1366x768, 1024x768, and 390x844 | passing; independent sidebar/message scroll, fixed footer/header/composer, mobile drawer, live stream/Stop, telemetry, Models panel, Auto new chat, and console errors 0 verified |
| Context and memory | `uv run python evaluation/run_context_stress.py --session-id <real-ui-session>` | passing (re-verified 2026-11-22 on the new ranking/recall code via API-driven session): 12/12 checks, including durable goal, updated gravity, five open test tasks, historical answer, and final JUnit implementation |
| Long conversation and recovery | 40-turn bounded unit test; 30-turn live session; backend restart; rebuild endpoint | passing: raw messages preserved, summary boundary persisted, context survived restart, rebuild rederived context |
| Router model switch | live `PUT /api/v1/models/router`, Auto chat, restore defaults | passing: route and context tasks both used the assigned `qwen3:1.7b`; defaults restored to `qwen3:0.6b` |
| Context Mesh privacy | backend projection test + frontend Context view test | passing: system prompts are excluded; projection remains session-scoped, bounded, and read-only |
| Dependency/security review | `npm audit --audit-level=moderate`; `npm ci --dry-run --ignore-scripts`; `uv lock --check` | passing: 0 npm vulnerabilities, locked installs valid |
| Repository hygiene | `git check-ignore`, tracked-file/path scan, secret/history review | passing: local data/artifacts excluded; no credential values found |
