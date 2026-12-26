import { Brain, MessageSquare, ScrollText, Send, Split, type LucideIcon } from "lucide-react";

import type { MeshTimelineEvent } from "../api/types";

interface Props { events: MeshTimelineEvent[]; onShowMessage: (messageId: number) => void; }

function iconFor(type: string): LucideIcon {
  if (type === "EXPERT_SELECTED") return Split;
  if (type === "CONTEXT_BUILT") return Send;
  if (type === "SUMMARY_UPDATED") return ScrollText;
  return type.startsWith("MEMORY_") ? Brain : MessageSquare;
}

/** Everything that happened in the chat, newest first and grouped by day. */
export function ContextTimeline({ events, onShowMessage }: Props) {
  if (events.length === 0) return <div className="mesh-empty"><h3>Nothing has happened yet</h3><p>Messages, notes and summaries appear here in the order they were made.</p></div>;
  const days = new Map<string, MeshTimelineEvent[]>();
  for (const event of [...events].reverse()) {
    const day = new Date(event.created_at).toLocaleDateString([], { dateStyle: "long" });
    days.set(day, [...(days.get(day) ?? []), event]);
  }
  return (
    <div className="mesh-page">
      {[...days].map(([day, entries]) => (
        <section key={day}>
          <h4>{day}</h4>
          <ol className="mesh-timeline">
            {entries.map((event) => {
              const Icon = iconFor(event.type);
              const messageId = event.message_id;
              return (
                <li key={event.id}>
                  <time dateTime={event.created_at}>{new Date(event.created_at).toLocaleTimeString([], { timeStyle: "medium" })}</time>
                  <span className="mesh-timeline-icon"><Icon size={14} aria-hidden="true" /></span>
                  <div><strong>{event.title}</strong><p>{event.detail}</p></div>
                  {messageId != null && <button type="button" className="button quiet" onClick={() => onShowMessage(messageId)} aria-label={`Show message #${messageId} on the map`}>#{messageId}</button>}
                </li>
              );
            })}
          </ol>
        </section>
      ))}
    </div>
  );
}
