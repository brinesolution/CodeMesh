import { Plus, Search, Trash2, X } from "lucide-react";
import { useMemo, useState } from "react";

import type { SessionSummary } from "../../api/types";
import { groupSessions } from "../../lib/sessionGroups";

interface Props {
  sessions: SessionSummary[];
  activeId: string | null;
  open: boolean;
  /** The backend cannot be reached, so an empty list does not mean there are no chats. */
  offline?: boolean;
  onNew: () => void;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onClose: () => void;
}

/** A search box for three chats is clutter. */
const FILTER_FROM = 8;

export function Sidebar({ sessions, activeId, open, offline = false, onNew, onSelect, onDelete, onClose }: Props) {
  const [confirmingId, setConfirmingId] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const query = sessions.length >= FILTER_FROM ? filter.trim().toLowerCase() : "";
  const groups = useMemo(() => groupSessions(sessions.filter((session) => session.title.toLowerCase().includes(query))), [query, sessions]);

  return (
    <aside className={`sidebar ${open ? "open" : ""}`} aria-label="Conversations">
      <div className="sidebar-header">
        <div className="brand">
          <BrandMark />
          CodeMesh
          <button type="button" className="icon-button mobile-only" onClick={onClose} aria-label="Close sidebar"><X size={17} /></button>
        </div>
        <button type="button" className="button primary new-chat" onClick={onNew}><Plus size={17} />New chat</button>
        {sessions.length >= FILTER_FROM && <div className="chat-filter"><Search size={14} aria-hidden="true" /><input className="field" type="search" value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Find a chat" aria-label="Find a chat" /></div>}
      </div>

      <nav className="sidebar-history" aria-label="Chats">
        {groups.length === 0 && <p className="sidebar-empty">{query ? "No chat has that in its title." : offline ? "Chats cannot be loaded while the backend is offline." : "Your chats will appear here."}</p>}
        {groups.map((group) => (
          <section key={group.label} className="session-group">
            <h2>{group.label}</h2>
            {group.sessions.map((session) => session.id === confirmingId ? (
              <div key={session.id} className="session-item confirming" role="group" aria-label={`Delete ${session.title}?`} onKeyDown={(event) => { if (event.key === "Escape") { event.stopPropagation(); setConfirmingId(null); } }}>
                <span className="session-title">Delete this chat?</span>
                <button type="button" className="button danger" onClick={() => { setConfirmingId(null); onDelete(session.id); }}>Delete</button>
                <button type="button" className="button" autoFocus onClick={() => setConfirmingId(null)}>Keep</button>
              </div>
            ) : (
              <div key={session.id} className={`session-item ${session.id === activeId ? "active" : ""}`}>
                <button type="button" className="session-open" aria-current={session.id === activeId ? "true" : undefined} onClick={() => onSelect(session.id)}><span className="session-title" title={session.title}>{session.title}</span></button>
                <button type="button" className="icon-button small session-delete" onClick={() => setConfirmingId(session.id)} aria-label={`Delete ${session.title}`}><Trash2 size={14} /></button>
              </div>
            ))}
          </section>
        ))}
      </nav>

      <footer className="sidebar-footer">Your chats and models stay on this computer.</footer>
    </aside>
  );
}

function BrandMark() {
  return (
    <svg width="26" height="26" viewBox="0 0 64 64" aria-hidden="true">
      <path d="M32 6 55 19v26L32 58 9 45V19Z" fill="var(--accent)" />
      <path d="M32 6 55 19 32 32 9 19Z" fill="var(--stem)" />
      <path d="M32 32v26l23-13V19Z" fill="var(--coding)" />
    </svg>
  );
}
