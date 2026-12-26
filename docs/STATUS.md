# Status

Last verified: 2026-12-26 on Windows 11, 16 GB RAM, RTX 4070 Laptop (8 GB), with the four default models.

CodeMesh works as a local, single-user app: chat with automatic choice of expert, memory you can see and change, Context Mesh, model selection, and light and dark themes. Docker and AWS deployment has not been started.

## Results of the last full check

| Check | Result |
|---|---|
| Offline suite (`scripts/test.ps1`) | passed: 582 backend, 46 evaluation, and 132 frontend tests, plus lint, types, and build |
| Live 20-turn chat through the page | 12 of 12 checks |
| Live five-chat benchmark | accepted: 75 of 75 turns completed, 69 routes and 68 answers as expected |
| Typical answer time in that benchmark | 5.6 s (12.6 s in September) |
| Browser flow in Chrome, light and dark | passed, no console errors |
| `npm audit` | 0 vulnerabilities |

`TEST_MATRIX.md` lists every check with its command.

## What changed on 2026-12-26

- **Answers:** Regenerate answers the prompt on screen. Correct maths is no longer marked wrong and replaced. Answers that were cut off say so and can be continued.
- **Memory:** only what the user states is kept, in the user's words. Notes can be added, corrected, and forgotten. A failed model call or rebuild never erases the summary or the notes.
- **Routing:** single words no longer overrule the router, its confidence comes from token probability, and earlier messages are shown to it only for follow-ups.
- **Speed:** hidden thinking is off, no model call runs before the answer except routing, specialists stay loaded, and the page redraws only what changed.
- **Limits:** prompts are sized to the model's window. Idle models are unloaded when RAM runs short.
- **Safety:** the API refuses other hosts and other websites.
- **Design:** new light and dark themes, a new layout, and a readable Context Mesh map.
- **Scripts:** setup and launch report failures instead of claiming success.

`DECISIONS.md` gives the reasons and the measurements.

## Known limits

- The default router (`qwen3:0.6b`) still picks the wrong expert for about one new question in six. Choosing the expert below the text box always works. `qwen3:1.7b` as router was not clearly better with the current prompt (about 61 of 73 held-out prompts against 60).
- Rolling summaries written by the small router model are of modest quality. Notes are more reliable, because they are the user's own sentences.
- The first load of a model from disk can take up to a minute after the computer starts.
- There is no migration framework. A change to an existing table needs a migration plan first.
- Titles of chats created before 2026-12-26 may end in the middle of a word.

## Earlier passes

The text below was written at the time and is kept as a record. Numbers, names, and limits in it may no longer hold.

Final verification: 87 fast backend tests passed (live tests are run separately), 42 offline evaluation tests passed, backend and evaluation Ruff passed, frontend typecheck/build passed, and 48 frontend tests passed (`scripts/test.ps1` exit 0). Formal routing scored 120/120 (100.00%); the five-chat postfix pass completed 75/75 turns with 75/75 routes, 63/63 context-reference checks, zero errors, and all five final checks. The six classroom prompts passed 6/6 with exact specialist models. Browser checks covered 1920×1080, 1366×768, 1024×768, and 390×844 with fixed-shell scroll independence, Auto new-chat default, streaming Stop visibility, model configuration, mobile drawer, and zero console errors.

The protected baseline evaluation/reports/five_chat_stress_test.json remains unchanged at SHA256 97FD3AFCEBCB1FE0A4138B4F654EBCF7ECE8BB5FACCE40BD3B07227C8FC396BD.

Context Mesh is session-scoped and bounded. It exposes graph, operational context-package inputs, timeline, and read-only storage mappings; specialist system prompts, hidden reasoning, and other sessions are not returned.

Repository release checks: one root `.env.example`, ignored real SQLite data, environments, logs, browser artifacts, and model files; duplicate/internal release files removed from the working tree; locked `uv`/npm installs; production and development npm audits report zero vulnerabilities; no credential values found in the tracked source/history review; Windows `dev.ps1` launch and `stop.ps1` cleanup verified.

Fresh-clone gate: a tracked-only detached worktree bootstrapped with `scripts/bootstrap.ps1`, initialized a clean SQLite database, passed failure-state checks, and passed the complete 53-backend/16-frontend test and build suite before being removed.

Performance evidence from local v1 remains documented in `docs/TEST_MATRIX.md`: router-plus-specialist operation, measured route/generation/model-switch latency, RAM/VRAM, and GPU utilization on the target Windows machine.

Reliability pass (2026-11-22): `stop.ps1` verifies process start time before stopping a recorded PID and `dev.ps1` discards stale records; `test.ps1` fails on any native nonzero exit; stream cancellation preserves asyncio cancellation; a failed first session load no longer strands the composer; Context Mesh ignores superseded responses; the graph lays nodes out without overlap; the telemetry drawer is a keyboard-accessible modal; the comparator rejects incomplete baselines and reports N/A; the five-chat benchmark has quality acceptance gates and exit codes; evaluation lint/tests and Windows script self-tests run in CI; session list and prompt limits are bounded and consistent; and the main JS bundle dropped from about 1.57 MB to about 720 KB by lazy-loading Context Mesh and the syntax highlighter. Browser smoke and live-model evaluation were not re-run for this pass.

Chat-quality pass (2026-11-22): specialists now receive an explicit context window (`CODEMESH_SPECIALIST_NUM_CTX`, default 8192) so Ollama no longer silently truncates long prompts from the start, a token cap, and per-role temperature; `<think>` reasoning is stripped from streams and never persisted; empty answers become an `EMPTY_RESPONSE` error; invalid Python gets one automatic repair attempt (`CODEMESH_AUTO_REPAIR_ENABLED`); STEM answers have their stated arithmetic recomputed; the router sees recent turns and keeps unsure follow-ups on the previous specialist; shared context is one system block instead of several interleaved system messages; the router prompt no longer contains doubled braces; the router model is never unloaded as a "previous specialist"; the current prompt is excluded by message id rather than by text; and per-turn history scans are bounded. The UI shows the current phase (routing, loading, generating, repairing). None of this was measured against a live model (Ollama was not running); re-run `evaluation/run_routing_eval.py` on both datasets and the five-chat benchmark before relying on it.

Follow-up fixes (2026-11-22, measured live against Ollama): the router `reason` field was capped at 160 characters and qwen3:0.6b often writes longer ones, so valid routing decisions were rejected and replaced by the keyword fallback (about one call in four); long reasons are now shortened and confidence is normalized. With that fixed, the router alone scores 94/120 on the tuned routing set and 7/9 on the held-out set, keyword guardrails alone 120/120 and 5/9, and the combined policy 120/120 and 7/9 (the "no keyword matched" override was removed: it never helped and cost one held-out case). Projectile-specific memory rules moved to `context/domain_rules.py` and only run for a projectile topic; generic topic inference ("I am building a weather app" becomes Weather App) replaces the hard-coded topic. Context reference detection counts explicit back-references everywhere but bare pronouns only in short follow-ups. The Context Mesh reads a head/tail window with true totals, so its payload no longer grows with session length.

Router model comparison (live, same 129 prompts, same prompt and guardrails): qwen3:0.6b routes 94/120 tuned and 7/9 held-out on its own at about 1.0 s per decision, with confidence that is only ever 0 or 1; qwen3:1.7b routes 105/120 and 9/9 on its own at about 2.3 s per decision with graded confidence, and combined with the guardrails scores 120/120 and 9/9. The default stays qwen3:0.6b (it halves routing latency); switching the Router role to qwen3:1.7b in the Models panel is the recommended option when routing accuracy matters more than about 1.2 s per message. Live end-to-end routing on the current code: 120/120 tuned, 6/9 held-out with the 0.6B default.

Memory/context/real-time pass (2026-11-22): context sections have budget caps so a long summary cannot starve recent turns; memory is ranked by relevance, category, topic, and recency instead of taken in insertion order; older relevant messages are recalled beyond the recent window; oversized messages are shortened in the middle; roles are normalized to alternating turns; a session accepts one in-flight answer at a time (`SESSION_BUSY`, with a short grace for Stop-then-Resend); interrupted answers are persisted; and the stream emits heartbeats. Covered by offline tests (174 backend); see the live context-stress result recorded below if present.

Live validation loop (2026-11-22, real models via the API, 20-turn context stress): the first live run of the new context code failed 4 of 12 checks, which exposed three regressions of my own changes and one design weakness. Fixed in order: (1) projectile domain rules are now sticky for the session through remembered topics, because the 0.6B router's per-turn topic wobbles; (2) a bare "implement ..." request is a weak goal signal and never replaces an explicit goal; (3) the goal and history blocks sit directly before the user's request again, since moving them to the front made a 1.7B specialist ignore them; (4) goal wording uses the stable remembered project name instead of the router's per-turn topic; (5) planned work (`open_tasks`) is never pruned, is boosted for "remaining/planned/next" requests, and is shown beside the request; (6) router-selected memory ids became a ranking boost instead of an exclusive filter, and overview requests (summarize, recap, specification) keep all memory, after a single-id router pick starved a "summarize the specification" answer. Result: 12 of 12 stress checks passed. Real-time behaviour verified against the live server: a concurrent send to a busy session is rejected with SESSION_BUSY after the 3 s grace, Stop keeps the partial answer as `interrupted`, and Stop followed by an immediate Resend succeeds. MyPy now gates the backend (clean on 63 files) in `test.ps1` and CI.
