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
