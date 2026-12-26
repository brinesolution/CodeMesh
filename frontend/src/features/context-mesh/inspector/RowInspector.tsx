import { ArrowLeft, Pencil, Trash2, X } from "lucide-react";
import { useState } from "react";

import { NoteForm } from "../../../components/telemetry/NoteText";
import type { MeshRow } from "../graph/boardLayout";

interface Props {
  row: MeshRow | null;
  busy: boolean;
  error: string | null;
  onEdit: (text: string) => Promise<boolean>;
  onForget: () => void;
  onShowSource: (messageId: number) => void;
  onClose: () => void;
}

export function RowInspector({ row, ...actions }: Props) {
  if (!row) return (
    <aside className="mesh-inspector" aria-label="Details">
      <h3>How to read this</h3>
      <p>Your messages are on the left. What was kept from them is in the middle. The right side shows what the model was given with your last question, and its answer.</p>
      <p><span className="mesh-sent-dot" aria-hidden="true" />marks what went along with that question.</p>
      <p>Select a row to follow its lines, read all of it, or correct a note.</p>
    </aside>
  );
  return <SelectedRow key={row.id} row={row} {...actions} />;
}

function SelectedRow({ row, busy, error, onEdit, onForget, onShowSource, onClose }: Props & { row: MeshRow }) {
  const [editing, setEditing] = useState(false);
  const { label, text, facts, sourceMessageId, editable } = row.detail;
  return (
    <aside className="mesh-inspector open" aria-label="Details">
      <div className="mesh-inspector-head"><h3>{label}</h3><button type="button" className="icon-button small" onClick={onClose} aria-label="Close details"><X size={15} /></button></div>
      {error && <div className="notice error" role="alert"><span>{error}</span></div>}
      {editing
        ? <NoteForm label={`Edit ${label.toLowerCase()}`} initial={text} busy={busy} onCancel={() => setEditing(false)} onSubmit={async (next) => { if (next === text || await onEdit(next)) setEditing(false); return false; }} />
        : text && <p className="mesh-inspector-text">{text}</p>}
      {!editing && (editable || sourceMessageId != null) && <div className="mesh-inspector-actions">
        {sourceMessageId != null && <button type="button" className="button" onClick={() => onShowSource(sourceMessageId)}><ArrowLeft size={14} />{row.kind === "summary" ? `Show message #${sourceMessageId}` : "Show source"}</button>}
        {editable && <button type="button" className="button" onClick={() => setEditing(true)} disabled={busy}><Pencil size={14} />Edit</button>}
        {editable && <button type="button" className="button danger" onClick={onForget} disabled={busy}><Trash2 size={14} />Forget</button>}
      </div>}
      {facts.length > 0 && <dl className="value-list">{facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>}
    </aside>
  );
}
