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

Per chat turn the orchestrator: persists the user message; routes it (Auto mode gives the router the last few turns and the previous specialist, so an unsure router keeps a follow-up such as "now explain that" on the same expert); analyzes context; builds one shared-context system block (summary, memory, goal, history) ahead of strictly alternating dialogue; streams the specialist with per-role sampling options (lower temperature for Coding and STEM, a context window sized for the assembled prompt, and a hard token cap); removes any `<think>` reasoning from the stream; rejects empty answers; runs deterministic validators (Python syntax, recomputed plain-number arithmetic); and, if a validator reports `invalid`, makes one bounded repair attempt and emits a `replace` event with the corrected answer. Maintenance (memory and summary updates) runs afterwards off the chat path.

Context assembly (`core/context_manager.py`) spends a per-expert character budget in priority order with per-section caps: rolling summary (at most 35%), ranked structured memory (at most 25%), recalled older messages (at most 20%), then the recent turns with whatever remains. Memory items are ranked by lexical relevance to the current request (`context/relevance.py`, a dependency-free BM25-style scorer), topic match, category priority (constraints and decisions before loose facts), and recency, and packed best-first. Recall scans the session's recent history (bounded to 400 messages) for older messages outside the recent window that share informative terms with the request, so exact details such as a function name survive beyond the lossy summary. Oversized messages are shortened in the middle rather than dropped, and the dialogue is normalized to alternating roles (failed turns can leave consecutive user messages).

Real-time behaviour: the orchestrator allows one in-flight answer per session (a new request waits briefly for a winding-down one, such as Stop followed by Resend, then reports `SESSION_BUSY`); an answer that is stopped or fails mid-stream is saved with `validation_status="interrupted"` so the stored conversation and the next turn's context match what the user saw; and the NDJSON stream emits a `heartbeat` event after each quiet interval (default 8 s) so cold model loads do not look like a dead connection.

The `ModelRegistry` is the single source for role assignments. The router and context services resolve the current Router model at request time; the orchestrator resolves the active specialist model through the same registry. The Models panel reads the local Ollama catalog and validates assignments before changing them.

The frontend is an explicit fixed-height shell. Sidebar history and the main message list own independent scroll regions, while the header, sidebar status/footer, and composer remain visible. Streaming uses NDJSON over `fetch`, so the local UI does not require WebSockets.

Context Mesh is a read-only, session-scoped projection. The backend bounds message content and context-run history, returns selected semantic metadata, and maps storage rows without accepting SQL or file paths. The frontend owns graph coordinates and presentation.

The local SQLite schema is created by `Base.metadata.create_all` on startup. Raw messages remain the recovery source; summaries, memory, and context-run records are additive derived state. Docker/AWS seams are documented separately and are not part of local v1.
