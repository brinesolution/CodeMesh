import { describe, expect, it } from "vitest";

import type { ContextMeshData, MeshMemoryItem } from "../api/types";
import { buildContextGraph, NODE_HEIGHT, NODE_WIDTH, type GraphFilter, type MeshNode } from "./graphAdapter";

const filters: Record<GraphFilter, boolean> = { messages: true, summary: true, memory: true, router: true, context: true, storage: true };

function memoryItem(id: number): MeshMemoryItem {
  return { id: `m${id}`, key: `k${id}`, text: `Memory item ${id}`, source_message_id: id, updated_at: "2026-09-20T10:08:00Z", topic: "t", status: "current" } as MeshMemoryItem;
}

function fixture(messageCount: number, memoryCount = 0, tableCount = 4): ContextMeshData {
  const messages = Array.from({ length: messageCount }, (_, index) => ({
    id: index + 1, role: index % 2 ? "assistant" : "user", content_preview: `Message ${index + 1}`, content_length: 10,
    created_at: "2026-09-20T10:00:00Z", route: null, model: null, route_confidence: null, is_recent: index >= messageCount - 6, is_current_prompt: false,
  }));
  return {
    session: { id: "session-1", title: "Chat", mode: "auto", created_at: "", updated_at: "" },
    router: { model: "qwen3:0.6b" },
    summary: { text: "", through_message_id: null, model: null, updated_at: null, message_count: 0 },
    memory: { facts: Array.from({ length: memoryCount }, (_, i) => memoryItem(i)), decisions: [memoryItem(900)], constraints: [], preferences: [], current_goal: "Ship it", open_tasks: [], topics: ["a", "b"] },
    memory_history: [],
    recent_context: { message_ids: [], count: 0 },
    messages,
    latest_context_package: null,
    context_settings: {} as never,
    latest_maintenance: null,
    timeline: [],
    storage: { database: "SQLite", database_name: "codemesh.db", current_session_id: "session-1", tables: Array.from({ length: tableCount }, (_, i) => ({ name: `t${i}`, columns: ["id"], row_count: i })) },
  } as unknown as ContextMeshData;
}

function overlaps(a: MeshNode, b: MeshNode): boolean {
  return a.position.x < b.position.x + NODE_WIDTH && b.position.x < a.position.x + NODE_WIDTH
    && a.position.y < b.position.y + NODE_HEIGHT && b.position.y < a.position.y + NODE_HEIGHT;
}

function expectNoOverlap(nodes: MeshNode[]) {
  const collisions: string[] = [];
  nodes.forEach((a, i) => nodes.slice(i + 1).forEach((b) => { if (overlaps(a, b)) collisions.push(`${a.id} x ${b.id}`); }));
  expect(collisions).toEqual([]);
}

describe("buildContextGraph layout", () => {
  it.each([5, 12, 40, 41, 120])("places %i messages without overlapping node bounds", (count) => {
    const { nodes } = buildContextGraph(fixture(count, 6), { filters, showSuperseded: true, search: "" });
    expectNoOverlap(nodes);
  });

  it("keeps large memory sets and many tables collision-free", () => {
    const { nodes } = buildContextGraph(fixture(60, 40, 12), { filters, showSuperseded: true, search: "" });
    expectNoOverlap(nodes);
  });

  it("stays collision-free and deterministic when filtering to matches only", () => {
    const options = { filters, showSuperseded: true, search: "Memory item", matchesOnly: true };
    const first = buildContextGraph(fixture(41, 10), options);
    const second = buildContextGraph(fixture(41, 10), options);
    expectNoOverlap(first.nodes);
    expect(first.nodes.map((node) => [node.id, node.position])).toEqual(second.nodes.map((node) => [node.id, node.position]));
    expect(first.nodes.length).toBeGreaterThan(0);
  });

  it("returns no nodes when a search matches nothing and matches-only is on", () => {
    const { nodes } = buildContextGraph(fixture(10, 2), { filters, showSuperseded: true, search: "zzz-no-match", matchesOnly: true });
    expect(nodes).toEqual([]);
  });
});
