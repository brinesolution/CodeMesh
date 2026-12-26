import { formatDate, formatMs, modelDisplayLabel } from "../../../lib/format";
import { asMode, EXPERTS } from "../../../lib/experts";
import { noteSource } from "../../../lib/memory";
import type { MeshContextPackage, MeshMaintenance } from "../api/types";

interface Props { sent: MeshContextPackage | null; maintenance: MeshMaintenance | null; }

const WORK_STATUS: Record<string, string> = { updated: "Updated", fallback: "Updated by the built-in rules", empty: "Nothing to keep", skipped: "Nothing to keep", not_due: "Not needed yet", disabled: "Switched off", failed: "Failed", cancelled: "Stopped" };
const workStatus = (value: string | null) => (value ? WORK_STATUS[value] ?? value.replaceAll("_", " ") : "Not recorded");

/** The full text the model was given for the newest answer. */
export function LastAnswerView({ sent, maintenance }: Props) {
  if (!sent) return <div className="mesh-empty"><h3>No answer yet</h3><p>Ask something, and everything the model was given for it can be read here.</p></div>;
  const expert = asMode(sent.expert);
  const Icon = EXPERTS[expert].icon;
  return (
    <div className="mesh-page">
      <div className="mesh-page-head" data-expert={expert}>
        <h3><span className="expert-mark" aria-hidden="true"><Icon size={16} /></span>{sent.expert_name}</h3>
        <p>{modelDisplayLabel(sent.model)} was given {sent.approx_context_size.toLocaleString()} characters on {formatDate(sent.created_at)}.</p>
      </div>
      <section><h4>Your question</h4><p className="mesh-quote">{sent.current_prompt || "Not recorded"}</p></section>
      {sent.current_goal && <section><h4>Goal</h4><p>{sent.current_goal}</p></section>}
      <section>
        <h4>Notes</h4>
        {sent.memory_items.length > 0 ? <ul>{sent.memory_items.map((item) => <li key={item.id}>{item.text} <small>{noteSource(item)}</small></li>)}</ul> : <p className="mesh-none">None went along.</p>}
      </section>
      <section>
        <h4>Summary{sent.summary_included && sent.summary_through_message_id ? `, up to message #${sent.summary_through_message_id}` : ""}</h4>
        {sent.summary_included ? <p className="mesh-long-text">{sent.summary_text || "Not recorded"}</p> : <p className="mesh-none">It did not go along.</p>}
      </section>
      <section>
        <h4>Recent messages</h4>
        {sent.recent_messages.length > 0 ? sent.recent_messages.map((message) => <div className="mesh-said" key={message.id}><small>{message.role === "user" ? "You" : "Answer"} #{message.id}</small><p className="mesh-long-text">{message.content}</p></div>) : <p className="mesh-none">None went along.</p>}
      </section>
      {maintenance && <section>
        <h4>After the answer</h4>
        <dl className="value-list">
          <div><dt>Notes</dt><dd>{workStatus(maintenance.memory_status)}</dd></div>
          <div><dt>Summary</dt><dd>{workStatus(maintenance.summary_status)}</dd></div>
          {maintenance.latency_ms != null && <div><dt>Time taken</dt><dd>{formatMs(maintenance.latency_ms)}</dd></div>}
          {maintenance.error && <div><dt>Problem</dt><dd>{maintenance.error}</dd></div>}
        </dl>
      </section>}
    </div>
  );
}
