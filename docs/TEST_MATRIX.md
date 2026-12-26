# Test matrix

Results from 2026-12-26 unless a row says otherwise. Offline checks need no Ollama. Live checks need a running CodeMesh with the four default models.

## Offline

| Area | Command | Result |
|---|---|---|
| Everything below in one run | `.\scripts\test.ps1` | passed |
| Backend lint and types | `uv run ruff check app tests`; `uv run mypy app` (in `backend`) | passed, 70 files |
| Backend tests | `uv run pytest -q` (in `backend`) | 582 passed, 5 live tests left out |
| Evaluation helpers | `uv run pytest evaluation -q`; `uv run ruff check evaluation` | 46 passed |
| Frontend | `npm run typecheck`; `npm test`; `npm run build` (in `frontend`) | 132 tests in 24 files passed, build passed |
| Script safety | `.\scripts\selftest.ps1` | passed: a reused process number is left alone, failed installs and servers that end are reported |
| Dependencies | `npm audit`; `npm ci --dry-run --ignore-scripts`; `uv lock --check` | 0 npm vulnerabilities, lock files valid |

## Live

| Area | Command | Result |
|---|---|---|
| Models | `uv run pytest -m live -q` (in `backend`) | 5 passed |
| Demo prompts | the six prompts in `DEMO.md` | 6 of 6 answered by the right expert |
| Routing, single questions | `evaluation/run_routing_eval.py` with each dataset | 60 of 73 held-out, 109 of 120 tuned |
| Routing inside a chat | the same with `routing_inchat_cases.json` | 33 of 40 held-out |
| Five chats, 75 turns | `evaluation/run_five_chat_postfix.py` | accepted: 75 turns completed without an error, 69 routes, 68 answer checks, 58 of 63 turns that needed earlier messages, all final checks. Typical turn 5.6 s, 90% under 12.5 s (September: 12.6 s and 22.2 s) |
| Long chat, 20 turns | prompts from `context_stress_cases.json` typed into the page, then `evaluation/run_context_stress.py --session-id <id>` | 12 of 12 checks |
| RAM during the five chats | sampled every 5 s on 16 GB | never below 1.9 GB free (0.3 GB before idle models were unloaded) |
| Prompt size | Ollama log after 9,419 requests | no prompt was cut off; the longest had 4,975 of 8,192 tokens |
| Browser smoke test | `.\scripts\browser-smoke.ps1` | passed |
| Launch and stop | `.\scripts\dev.ps1`, then `.\scripts\stop.ps1` | passed: both servers answered, all processes ended, stored chats unchanged |
| Browser, whole flow | Chrome, 22 steps: themes, starter prompt, choosing an expert, notes, map, search, deleting a chat | passed, no console errors |
| Browser, layouts | screenshots at 1440, 820 and 390 pixels wide in both themes; Ollama off, backend off, and a missing model simulated in the page | no console errors; a sample of the screenshots was checked by eye and looked right |
| Latency per expert | `evaluation/run_latency_eval.py --warmup 1 --rounds 5` | not repeated since September; the five-chat run above has newer times |

How to compare two reports is described in `evaluation/README.md`.

## Not covered

- Browsers other than Chrome, and screen readers.
- Computers without an NVIDIA GPU, and macOS or Linux.
- Chats longer than 40 messages with live models. Longer ones are covered by offline tests only.
