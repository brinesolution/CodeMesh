import { Pencil, Trash2 } from "lucide-react";
import { useState } from "react";

import { NOTE_MAX_LENGTH } from "../../lib/memory";

interface FormProps {
  label: string;
  initial?: string;
  submitLabel?: string;
  busy: boolean;
  /** Resolves to whether it was saved; a failed save keeps the text in the form. */
  onSubmit: (text: string) => Promise<boolean>;
  onCancel?: () => void;
  children?: React.ReactNode;
}

export function NoteForm({ label, initial = "", submitLabel = "Save", busy, onSubmit, onCancel, children }: FormProps) {
  const [text, setText] = useState(initial);
  const submit = async () => {
    const trimmed = text.trim();
    if (!trimmed || busy) return;
    if (await onSubmit(trimmed)) setText("");
  };
  return (
    <form className="note-form" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
      <textarea
        className="field" value={text} maxLength={NOTE_MAX_LENGTH} aria-label={label} placeholder={onCancel ? undefined : label} autoFocus={Boolean(onCancel)}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void submit(); }
          // Closes the form and not the panel around it.
          if (event.key === "Escape" && onCancel) { event.stopPropagation(); onCancel(); }
        }}
      />
      <div className="row">
        {children}
        <button type="submit" className="button primary" disabled={busy || !text.trim()}>{submitLabel}</button>
        {onCancel && <button type="button" className="button" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}

interface NoteProps {
  /** What the note is, for its buttons: "Edit goal", "Forget Use Java 21." */
  name: string;
  text: string;
  detail?: string;
  busy: boolean;
  onEdit: (text: string) => Promise<boolean>;
  onForget: () => void;
}

export function Note({ name, text, detail, busy, onEdit, onForget }: NoteProps) {
  const [editing, setEditing] = useState(false);
  if (editing) return <div className="note"><NoteForm label={`Edit ${name}`} initial={text} busy={busy} onCancel={() => setEditing(false)} onSubmit={async (next) => { const saved = next === text || await onEdit(next); if (saved) setEditing(false); return false; }} /></div>;
  return (
    <div className="note">
      <p>{text}{detail && <small>{detail}</small>}</p>
      <button type="button" className="icon-button small" onClick={() => setEditing(true)} disabled={busy} aria-label={`Edit ${name}`} title="Edit"><Pencil size={14} /></button>
      <button type="button" className="icon-button small" onClick={onForget} disabled={busy} aria-label={`Forget ${name}`} title="Forget"><Trash2 size={14} /></button>
    </div>
  );
}
