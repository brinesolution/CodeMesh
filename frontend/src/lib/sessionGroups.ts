import type { SessionSummary } from "../api/types";

export interface SessionGroup { label: string; sessions: SessionSummary[]; }

/** Chats by the day they were last used, newest first, without empty groups. */
export function groupSessions(sessions: SessionSummary[], now = new Date()): SessionGroup[] {
  const startOfDay = (daysAgo: number) => new Date(now.getFullYear(), now.getMonth(), now.getDate() - daysAgo).getTime();
  const groups: Array<SessionGroup & { from: number }> = [
    { label: "Today", from: startOfDay(0), sessions: [] },
    { label: "Yesterday", from: startOfDay(1), sessions: [] },
    { label: "Last 7 days", from: startOfDay(7), sessions: [] },
    { label: "Older", from: -Infinity, sessions: [] },
  ];
  for (const session of sessions) {
    const time = new Date(session.updated_at).getTime();
    // An unreadable date counts as old instead of hiding the chat.
    (groups.find((group) => time >= group.from) ?? groups[groups.length - 1]!).sessions.push(session);
  }
  return groups.filter((group) => group.sessions.length > 0).map(({ label, sessions: members }) => ({ label, sessions: members }));
}
