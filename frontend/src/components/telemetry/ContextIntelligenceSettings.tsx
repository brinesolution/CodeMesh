import { AlertTriangle, RotateCcw } from "lucide-react";

import { api } from "../../api/client";
import type { ContextIntelligenceSettings as Switches } from "../../api/types";
import { useResource } from "../../lib/useResource";

const ROWS: ReadonlyArray<{ key: keyof Switches; label: string; description: string }> = [
  { key: "shared_context_enabled", label: "Shared context", description: "Use the chat so far when answering. When this is off, every question is answered on its own." },
  { key: "recent_context_enabled", label: "Recent messages", description: "Send the latest messages along with the question." },
  { key: "structured_memory_enabled", label: "Memory notes", description: "Keep facts, decisions, limits and goals, and send the ones that fit the question." },
  { key: "rolling_summary_enabled", label: "Summary", description: "Condense older messages, so a long chat still fits the model." },
  { key: "reference_resolution_enabled", label: "References", description: "Notice words such as “that one” or “earlier” and send what they point to." },
  { key: "smart_context_analysis_enabled", label: "Topic detection", description: "Work out what the chat is about, in the background after each answer." },
  { key: "historical_changes_enabled", label: "Earlier values", description: "When you ask about something earlier, also send what a note said before it changed." },
];

export function ContextIntelligenceSettings() {
  const { data, error, busy, run } = useResource(api.getContextSettings);
  const sharedOff = data !== null && !data.effective.shared_context_enabled;

  return (
    <section className="panel-section" aria-labelledby="context-settings-heading">
      <div className="panel-heading">
        <div>
          <h3 id="context-settings-heading">What a model gets to see</h3>
          <p>Applies to every chat, from the next question on.</p>
        </div>
      </div>
      {error && <div className="notice error" role="alert"><AlertTriangle size={15} aria-hidden="true" /><span>{error}</span></div>}
      {!data && !error && <p className="panel-empty">Loading…</p>}
      {data && <>
        {sharedOff && <div className="notice"><AlertTriangle size={15} aria-hidden="true" /><span>Shared context is off, so the switches below have no effect. Their positions are kept.</span></div>}
        {ROWS.map(({ key, label, description }) => (
          <label className={`switch-row${sharedOff && key !== "shared_context_enabled" ? " ineffective" : ""}`} key={key}>
            <span><strong>{label}</strong><small>{description}</small></span>
            <input type="checkbox" role="switch" className="switch" aria-label={label} checked={data[key]} disabled={busy} onChange={(event) => { const value = event.target.checked; void run(() => api.updateContextSettings({ [key]: value })); }} />
          </label>
        ))}
        <div className="panel-footer"><span /><button type="button" className="button" onClick={() => void run(api.resetContextSettings)} disabled={busy}><RotateCcw size={14} />Restore defaults</button></div>
      </>}
    </section>
  );
}
