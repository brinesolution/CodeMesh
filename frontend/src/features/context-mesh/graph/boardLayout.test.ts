import { describe, expect, it } from "vitest";

import type { ContextMeshData, MeshMemoryItem, MeshMessage } from "../api/types";
import { buildMeshBoard, cardHeight, connectedRows, rowPosition, type Board, type BoardOptions } from "./boardLayout";

const options: BoardOptions = { width: 1080, search: "", matchesOnly: false, showReplaced: true, allMessages: false };

function note(id: string, source: number | null, text = `Note ${id}`): MeshMemoryItem {
  return { id, key: null, text, source_message_id: source, updated_at: "2026-09-20T10:08:00Z", topic: null, status: "current" };
}

function message(id: number): MeshMessage {
  const user = id % 2 === 1;
  return { id, role: user ? "user" : "assistant", content_preview: `Text of message ${id}`, content_length: 20, created_at: "2026-09-20T10:00:00Z", route: user ? null : "coding", model: user ? null : "qwen2.5-coder:3b", route_confidence: user ? null : 0.9, route_latency_ms: user ? null : 500, is_recent: false, is_current_prompt: false };
}

/** 20 messages: note `a` came from #3 and replaced an older value, note `b` from #19; the last question was #19. */
function fixture(changes: Partial<ContextMeshData> = {}, messageCount = 20): ContextMeshData {
  return {
    session: { id: "session-1", title: "Chat", mode: "auto", created_at: "", updated_at: "" },
    router: { model: "qwen3:0.6b" },
    summary: { text: "What was said before.", through_message_id: 8, model: "qwen3:0.6b", updated_at: null, message_count: 8 },
    memory: { facts: [note("a", 3)], decisions: [note("b", 19)], constraints: [], preferences: [], current_goal: "Ship it", open_tasks: [], topics: ["Java"] },
    memory_history: [{ event_id: 5, memory_id: "a", category: "facts", text: "Old value", status: "superseded", source_message_id: 3, replaced_by_id: "a", created_at: "2026-09-20T10:08:00Z" }],
    recent_context: { message_ids: [], count: 0 },
    messages: Array.from({ length: messageCount }, (_, index) => message(index + 1)),
    latest_context_package: {
      id: 1, expert: "coding", expert_name: "Coding Expert", model: "qwen2.5-coder:3b", router_model: "qwen3:0.6b", summary_included: true, summary_text: "What was said before.", summary_through_message_id: 8,
      memory_ids: ["a"], memory_items: [note("a", 3)], current_goal: "Ship it", recent_message_ids: [17, 18], recent_messages: [], current_message_id: 19, current_prompt: "Text of message 19", response_message_id: 20, approx_context_size: 1234, context_analysis: {}, created_at: "",
    },
    context_settings: {} as never,
    latest_maintenance: null,
    timeline: [],
    storage: { database: "SQLite", database_name: "codemesh.db", current_session_id: "session-1", tables: [] },
    ...changes,
  };
}

function rowsOf(board: Board, card: string): string[] {
  return board.cards.find(({ id }) => id === card)?.data.sections.flatMap((section) => section.rows.map((row) => row.id)) ?? [];
}

function expectTidy(board: Board, width: number) {
  const boxes = board.cards.map((card) => ({ id: card.id, left: card.position.x, top: card.position.y, right: card.position.x + card.width!, bottom: card.position.y + card.height! }));
  for (const box of boxes) {
    expect(box.left).toBeGreaterThanOrEqual(0);
    expect(box.right).toBeLessThanOrEqual(width);
    expect(box.bottom).toBeLessThanOrEqual(board.height);
  }
  const overlapping = boxes.flatMap((a, index) => boxes.slice(index + 1).filter((b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom).map((b) => `${a.id} x ${b.id}`));
  expect(overlapping).toEqual([]);
}

describe("buildMeshBoard layout", () => {
  it.each([390, 700, 760, 1080, 1360])("keeps every card inside a %i px wide board, without overlap", (width) => {
    const many = fixture({ memory: { ...fixture().memory, facts: Array.from({ length: 40 }, (_, index) => note(`f${index}`, index + 1)) } }, 120);
    for (const allMessages of [false, true]) {
      const board = buildMeshBoard(many, { ...options, width, allMessages });
      expect(board.cards).toHaveLength(5);
      expectTidy(board, width);
    }
  });

  it("stacks the cards and draws no lines on a narrow screen", () => {
    const board = buildMeshBoard(fixture(), { ...options, width: 390 });
    expect(new Set(board.cards.map((card) => card.position.x)).size).toBe(1);
    expect(board.links).toEqual([]);
    expect(connectedRows(board, fixture(), "memory-a")).toContain("message-3"); // selecting still works
  });

  it("gives the same board for the same data", () => {
    expect(buildMeshBoard(fixture(), options)).toEqual(buildMeshBoard(fixture(), options));
  });

  it("knows where a row is, so it can be brought into view", () => {
    const board = buildMeshBoard(fixture(), options);
    const memory = board.cards.find(({ id }) => id === "memory")!;
    const last = rowPosition(board, "topics")!;
    expect(last.y).toBeGreaterThan(rowPosition(board, "goal")!.y);
    expect(last.y).toBeLessThan(memory.position.y + cardHeight(memory.data));
    expect(rowPosition(board, "no-such-row")).toBeNull();
  });
});

describe("buildMeshBoard content", () => {
  it("shows the newest messages and those a note came from, and folds the rest", () => {
    const board = buildMeshBoard(fixture(), options);
    expect(rowsOf(board, "conversation")).toEqual(["gap-1-2", "message-3", "gap-4-12", ...Array.from({ length: 8 }, (_, index) => `message-${index + 13}`)]);
    expect(board.rows.get("gap-4-12")).toMatchObject({ text: "9 more messages", tag: "#4–12" });
    expect(rowsOf(buildMeshBoard(fixture(), { ...options, allMessages: true }), "conversation")).toHaveLength(20);
  });

  it("does not fold a single message", () => {
    expect(rowsOf(buildMeshBoard(fixture({}, 9), { ...options, showReplaced: false }), "conversation")[0]).toBe("message-1");
  });

  it("marks what went along with the last question", () => {
    const { rows } = buildMeshBoard(fixture(), options);
    const sent = [...rows.values()].filter((row) => row.sent).map((row) => row.id);
    expect(sent).toEqual(["message-17", "message-18", "message-19", "summary", "goal", "memory-a"]);
  });

  it("marks folded messages too when some of them went along", () => {
    const data = fixture({ memory: { ...fixture().memory, decisions: [note("b", 11)] } });
    data.latest_context_package = { ...data.latest_context_package!, recent_message_ids: [9, 10, 11, 12] };
    const { rows } = buildMeshBoard(data, options);
    expect(rows.get("gap-1-2")).toMatchObject({ sent: false });
    expect(rows.get("gap-4-10")).toMatchObject({ sent: true });
    expect(rows.get("message-12")).toMatchObject({ sent: true }); // stands alone between two shown messages
  });

  it("lists a replaced value under the note that took its place, unless switched off", () => {
    expect(rowsOf(buildMeshBoard(fixture(), options), "memory")).toEqual(["goal", "memory-a", "replaced-5", "memory-b", "topics"]);
    expect(rowsOf(buildMeshBoard(fixture(), { ...options, showReplaced: false }), "memory")).toEqual(["goal", "memory-a", "memory-b", "topics"]);
  });

  it("keeps a forgotten note's old value in its own section", () => {
    const data = fixture({ memory: { ...fixture().memory, facts: [] } });
    const memory = buildMeshBoard(data, options).cards.find(({ id }) => id === "memory")!;
    expect(memory.data.sections.find((section) => section.label === "No longer kept")?.rows.map((row) => row.id)).toEqual(["replaced-5"]);
  });

  it("says who picked the expert", () => {
    expect(buildMeshBoard(fixture(), options).rows.get("choice")).toMatchObject({ title: "Picked by the router", text: "Qwen3 0.6B, 90% sure" });
    const manual = fixture();
    manual.messages[19] = { ...manual.messages[19]!, route_confidence: 1, route_latency_ms: 0 };
    expect(buildMeshBoard(manual, options).rows.get("choice")).toMatchObject({ title: "Picked by you" });
  });

  it("describes an empty chat without inventing anything", () => {
    const empty = fixture({ messages: [], memory_history: [], latest_context_package: null, summary: { text: "", through_message_id: null, model: null, updated_at: null, message_count: 0 }, memory: { facts: [], decisions: [], constraints: [], preferences: [], current_goal: null, open_tasks: [], topics: [] } });
    const board = buildMeshBoard(empty, options);
    expect(board.rows.size).toBe(0);
    expect(board.links).toEqual([]);
    expect(board.cards.every((card) => card.data.empty.length > 0)).toBe(true);
    expectTidy(board, 1080);
  });
});

describe("buildMeshBoard links", () => {
  const ends = (board: Board, quiet: boolean) => board.links.filter((link) => link.data!.quiet === quiet).map((link) => `${link.data!.from}>${link.data!.to}`);

  it("connects each note to the message it came from and to the question it went along with", () => {
    const board = buildMeshBoard(fixture(), options);
    expect(ends(board, false)).toEqual(["gap-4-12>summary", "message-3>memory-a", "message-19>memory-b", "summary>sent-summary", "goal>sent-goal", "memory-a>sent-notes", "sent>answer"]);
    expect(ends(board, true)).toEqual(["message-17>sent-messages", "message-18>sent-messages", "message-19>sent-question", "message-20>answer"]);
  });

  it("only ever ends at rows and cards that are on the board", () => {
    for (const extra of [{}, { allMessages: true }, { search: "note b", matchesOnly: true }, { showReplaced: false }]) {
      const board = buildMeshBoard(fixture(), { ...options, ...extra });
      for (const link of board.links) {
        expect(board.cards.some((card) => card.id === link.source)).toBe(true);
        expect(board.cards.some((card) => card.id === link.target)).toBe(true);
        if (link.id !== "sent>answer") expect(board.rows.has(link.data!.from) && board.rows.has(link.data!.to)).toBe(true);
      }
    }
  });

  it("finds what belongs to a selected row", () => {
    const data = fixture();
    const board = buildMeshBoard(data, options);
    expect([...connectedRows(board, data, "memory-a")].sort()).toEqual(["memory-a", "message-3", "replaced-5", "sent-notes"]);
    expect([...connectedRows(board, data, "message-19")].sort()).toEqual(["memory-b", "message-19", "sent-question"]);
  });
});

describe("buildMeshBoard search", () => {
  it("marks matches and shows matching messages that are otherwise folded", () => {
    const board = buildMeshBoard(fixture(), { ...options, search: "MESSAGE 5" });
    expect(board.rows.get("message-5")).toMatchObject({ match: true });
    expect(board.rows.get("message-19")?.match).toBeUndefined();
    expect(board.matches).toBe(1);
  });

  it("hides everything else with matches only", () => {
    const board = buildMeshBoard(fixture(), { ...options, search: "note b", matchesOnly: true });
    expect([...board.rows.keys()]).toEqual(["memory-b"]);
    expect(board.cards.map((card) => card.id)).toEqual(["memory"]);
    expect(buildMeshBoard(fixture(), { ...options, search: "zzz", matchesOnly: true }).cards).toEqual([]);
  });
});
