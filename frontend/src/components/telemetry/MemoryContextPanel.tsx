import { AlertTriangle, RefreshCw, X } from "lucide-react";
import { useState } from "react";

import { api } from "../../api/client";
import type { MemoryKind } from "../../api/types";
import { formatDate } from "../../lib/format";
import { NOTE_KINDS, noteSource } from "../../lib/memory";
import { useResource } from "../../lib/useResource";
import { Note, NoteForm } from "./NoteText";

/** What this chat remembers. Everything the models wrote down can be corrected here. */
export function MemoryContextPanel({ sessionId }: { sessionId: string | null }) {
  // The key gives each chat its own panel, so an open form never moves to another chat.
  return sessionId
    ? <ChatMemory key={sessionId} sessionId={sessionId} />
    : <p className="panel-empty">Send a first message, and what the chat remembers will appear here.</p>;
}

function ChatMemory({ sessionId }: { sessionId: string }) {
  const { data: context, error, busy, refresh, run } = useResource(() => api.getSessionContext(sessionId));
  const [kind, setKind] = useState<MemoryKind>("facts");
  const [confirmingRebuild, setConfirmingRebuild] = useState(false);
  const goal = context?.memory.current_goal;
  const kinds = context ? NOTE_KINDS.filter((entry) => context.memory[entry.kind].length > 0) : [];

  return (
    <>
      <section className="panel-section" aria-labelledby="memory-heading">
        <div className="panel-heading">
          <div>
            <h3 id="memory-heading">What this chat remembers</h3>
            <p>Written down from your messages. Notes that fit a question are sent along with it.</p>
          </div>
          <button type="button" className="icon-button" onClick={() => void refresh()} disabled={busy} aria-label="Refresh memory" title="Refresh memory"><RefreshCw size={16} className={busy ? "spin" : ""} /></button>
        </div>
        {error && <div className="notice error" role="alert"><AlertTriangle size={15} aria-hidden="true" /><span>{error}</span></div>}
        {!context && !error && <p className="panel-empty">Loading…</p>}
        {context && <>
          {goal && <div className="note-group"><h4>Goal</h4><Note name="goal" text={goal} busy={busy} onEdit={(text) => run(() => api.setGoal(sessionId, text))} onForget={() => void run(() => api.setGoal(sessionId, null))} /></div>}
          {kinds.map(({ kind: category, label }) => (
            <div className="note-group" key={category}>
              <h4>{label}</h4>
              {context.memory[category].map((item) => <Note key={item.id} name={item.text} text={item.text} detail={noteSource(item)} busy={busy} onEdit={(text) => run(() => api.editNote(sessionId, item.id, text))} onForget={() => void run(() => api.deleteNote(sessionId, item.id))} />)}
            </div>
          ))}
          {!goal && kinds.length === 0 && <p className="panel-empty">Nothing yet. Say something worth keeping, such as “the budget is $500”, or add a note yourself.</p>}
          <NoteForm label="Add something to remember" submitLabel="Add" busy={busy} onSubmit={(text) => run(() => api.addNote(sessionId, kind, text))}>
            <select className="field" aria-label="Kind of note" value={kind} onChange={(event) => setKind(event.target.value as MemoryKind)}>{NOTE_KINDS.map((entry) => <option key={entry.kind} value={entry.kind}>{entry.one}</option>)}</select>
          </NoteForm>
          {context.memory.topics.length > 0 && <div className="note-group"><h4>Topics</h4><div className="topic-list">{context.memory.topics.map((topic) => <span className="pill" key={topic}>{topic}<button type="button" className="icon-button" onClick={() => void run(() => api.deleteTopic(sessionId, topic))} disabled={busy} aria-label={`Forget topic ${topic}`} title="Forget"><X size={12} /></button></span>)}</div></div>}
        </>}
      </section>
      {context && <section className="panel-section" aria-labelledby="summary-heading">
        <h3 id="summary-heading">Summary of older messages</h3>
        {context.summary
          ? <><p className="summary-text">{context.summary}</p>{context.summary_through_message_id != null && <p className="panel-note">Covers the chat up to message #{context.summary_through_message_id}.</p>}</>
          : <p className="panel-note">Not needed yet. It is written once the chat no longer fits in the recent messages.</p>}
        {confirmingRebuild
          ? <div className="panel-footer"><span>This reads the whole chat again and replaces your own edits. It can take a few minutes.</span><button type="button" className="button danger" onClick={() => { setConfirmingRebuild(false); void run(() => api.rebuildContext(sessionId)); }}>Rebuild</button><button type="button" className="button" autoFocus onClick={() => setConfirmingRebuild(false)}>Keep as it is</button></div>
          : <div className="panel-footer"><span>{context.last_updated ? `Updated ${formatDate(context.last_updated)}` : ""}</span><button type="button" className="button" onClick={() => setConfirmingRebuild(true)} disabled={busy}>{busy ? "Working…" : "Rebuild from the chat"}</button></div>}
      </section>}
    </>
  );
}
