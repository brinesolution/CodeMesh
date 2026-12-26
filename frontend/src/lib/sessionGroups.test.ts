import { describe, expect, it } from "vitest";

import { groupSessions } from "./sessionGroups";

const now = new Date(2026, 11, 26, 9, 0);
const chat = (id: string, updated: Date | string) => ({ id, title: id, created_at: "", updated_at: typeof updated === "string" ? updated : updated.toISOString(), preferred_mode: "auto" as const });

describe("groupSessions", () => {
  it("groups by calendar day in local time and leaves out empty groups", () => {
    const groups = groupSessions([
      chat("this morning", new Date(2026, 11, 26, 0, 1)),
      chat("late last night", new Date(2026, 11, 25, 23, 59)),
      chat("last week", new Date(2026, 11, 20, 12, 0)),
      chat("a year ago", new Date(2025, 11, 26, 9, 0)),
    ], now);
    expect(groups.map((group) => [group.label, group.sessions.map((session) => session.id)])).toEqual([
      ["Today", ["this morning"]], ["Yesterday", ["late last night"]], ["Last 7 days", ["last week"]], ["Older", ["a year ago"]],
    ]);
    expect(groupSessions([chat("only", now)], now).map((group) => group.label)).toEqual(["Today"]);
  });

  it("never drops a chat whose date cannot be read", () => {
    expect(groupSessions([chat("odd", "")], now)).toEqual([{ label: "Older", sessions: [expect.objectContaining({ id: "odd" })] }]);
  });
});
