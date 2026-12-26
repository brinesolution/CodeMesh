# Architecture

CodeMesh keeps the local request path modular:

```text
React chat
   ↓ HTTP / NDJSON
FastAPI routes
   ↓
Orchestrator ── RouterService ── ModelRegistry ── Ollama gateway
   │
   ├─ Context Intelligence → summaries and structured memory
   ├─ Specialist registry → Conversation / STEM / Coding prompts
   └─ ChatRepository → SQLite sessions, messages, context, and audit rows
```

## One chat turn

1. **Check and store.** A message that could not fit the specialist's window is refused before it is saved. Otherwise the user message is stored.
2. **Route.** In Auto mode the router model reads the message and may only name one of the three experts. It sees the last few turns only for a follow-up, because earlier messages pull new subjects to the previous expert. Its confidence is the token probability of that pick. Keyword rules may disagree with a sure router only when there is real evidence (numbers plus something to work out, a language plus something to build, a fact about this project). Lone words only settle an unsure router, and an unsure follow-up such as "now explain that" stays with the same expert.
3. **Decide what is needed.** The words of the request decide which background to include. No model call happens here.
4. **Build the prompt.** One system block (summary, memory, recalled messages) goes in front of strictly alternating dialogue; the goal and history sit next to the request. The size is estimated in tokens and background is reduced until at least a third of the window is left for the answer.
5. **Stream.** Each role has its own temperature, an explicit window, and an answer limit. Hidden thinking is off unless `CODEMESH_SPECIALIST_THINKING=auto`, and any `<think>` text is removed.
6. **Check.** Empty answers are rejected. Python syntax and plain-number arithmetic are recomputed. An answer that fails gets one repair attempt, which replaces the text (`replace` event) only if it passes the same check. Answers that were cut off are stored as `interrupted` or `truncated`, never as finished.
7. **Maintain, after the answer.** The router model sorts single sentences the user stated into a kind of note and labels the topic; the stored text is the user's own sentence. The summary is updated in batches. A failed or empty result changes nothing.

Context assembly (`core/context_manager.py`) spends a per-expert character budget in priority order with per-section caps: rolling summary (at most 35%), ranked structured memory (at most 25%), recalled older messages (at most 20%), then the recent turns with whatever remains. Memory items are ranked by lexical relevance to the current request (`context/relevance.py`, a dependency-free BM25-style scorer), topic match, category priority (constraints and decisions before loose facts), and recency, and packed best-first. Recall scans the session's recent history (bounded to 400 messages) for older messages outside the recent window that share informative terms with the request, so exact details such as a function name survive beyond the lossy summary. Oversized messages are shortened in the middle rather than dropped, and the dialogue is normalized to alternating roles (failed turns can leave consecutive user messages).

Real-time behaviour: the orchestrator allows one in-flight answer per session (a new request waits briefly for a winding-down one, such as Stop followed by Resend, then reports `SESSION_BUSY`); an answer that is stopped or fails mid-stream is saved with `validation_status="interrupted"` so the stored conversation and the next turn's context match what the user saw; and the NDJSON stream emits a `heartbeat` event after each quiet interval (default 8 s) so cold model loads do not look like a dead connection.

## Models

The `ModelRegistry` is the single source for role assignments; changed roles are stored in SQLite and survive a restart, the others follow `.env`. The router and context services resolve the current Router model at request time; the orchestrator resolves the active specialist model through the same registry. The Models tab reads the local Ollama catalog and validates assignments before changing them. The router model is loaded when the backend starts. Specialists stay loaded, so switching back is quick. Ollama removes a model when GPU memory runs out, and CodeMesh unloads idle models when free RAM falls below `CODEMESH_MIN_FREE_RAM_PERCENT`, because Ollama keeps past prompts of every loaded model in RAM.

## Frontend

The page is a fixed-height shell. The chat list and the messages scroll separately while the header and the composer stay visible. Colours live in `styles/tokens.css`, one set per theme and one colour per expert (`data-expert`); `index.html` sets the theme before the first paint. Streaming uses NDJSON over `fetch`, so the local UI does not require WebSockets.

Context Mesh reads one bounded, session-scoped projection (`GET /sessions/{id}/mesh`) that never contains specialist instructions. The frontend owns layout and presentation. Correcting or forgetting a note goes through the same memory endpoints as the System panel (`/sessions/{id}/memory`, `/goal`, `/topics`).

## Storage and access

The API has no login, so it answers only requests addressed to this computer and accepts changes only from the CodeMesh page or a local program (`CODEMESH_ALLOWED_HOSTS`, `CODEMESH_ALLOWED_ORIGINS`).

The local SQLite schema is created by `Base.metadata.create_all` on startup. Raw messages remain the recovery source; summaries, memory, and context-run records are additive derived state. Docker/AWS seams are documented separately and are not part of local v1.
