import type { MemoryItem, MemoryKind, StructuredMemory } from "../api/types";

/** The kinds of note a chat can keep, in the order they are shown everywhere. */
export const NOTE_KINDS: ReadonlyArray<{ kind: MemoryKind; label: string; one: string }> = [
  { kind: "facts", label: "Facts", one: "Fact" },
  { kind: "decisions", label: "Decisions", one: "Decision" },
  { kind: "constraints", label: "Limits", one: "Limit" },
  { kind: "preferences", label: "Preferences", one: "Preference" },
  { kind: "open_tasks", label: "Open tasks", one: "Open task" },
];

export const NOTE_MAX_LENGTH = 400;

export function noteCount(memory: Record<MemoryKind, readonly unknown[]> & Pick<StructuredMemory, "current_goal">): number {
  return NOTE_KINDS.reduce((total, { kind }) => total + memory[kind].length, memory.current_goal ? 1 : 0);
}

export function noteSource(item: Pick<MemoryItem, "source_message_id">): string {
  return item.source_message_id == null ? "Added by you" : `From message #${item.source_message_id}`;
}
