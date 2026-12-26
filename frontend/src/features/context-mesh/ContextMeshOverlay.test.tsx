import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ContextMeshData } from "./api/types";

const api = vi.hoisted(() => ({ editNote: vi.fn(), deleteNote: vi.fn(), setGoal: vi.fn() }));
vi.mock("../../api/client", () => ({ api }));

import { ContextMeshOverlay } from "./ContextMeshOverlay";

const mesh: ContextMeshData = {
  session: { id: "session-1", title: "Projectile Calculator", mode: "auto", created_at: "2026-09-20T10:00:00Z", updated_at: "2026-09-20T10:10:00Z" },
  router: { model: "qwen3:0.6b" },
  summary: { text: "The user is building a projectile calculator.", through_message_id: 12, model: "qwen3:0.6b", updated_at: "2026-09-20T10:09:00Z", message_count: 12 },
  memory: { facts: [], decisions: [{ id: "language", key: "project.language", text: "Language = Java 21", source_message_id: 12, updated_at: "2026-09-20T10:08:00Z", topic: "calculator", status: "current" }], constraints: [], preferences: [], current_goal: "Add JUnit tests", open_tasks: [], topics: ["Java"] },
  memory_history: [],
  recent_context: { message_ids: [12, 13], count: 2 },
  messages: [
    { id: 12, role: "user", content_preview: "Use Java 21.", content_length: 13, created_at: "2026-09-20T10:08:00Z", route: null, model: null, route_confidence: null, route_latency_ms: null, is_recent: true, is_current_prompt: false },
    { id: 13, role: "assistant", content_preview: "Java 21 is selected.", content_length: 21, created_at: "2026-09-20T10:09:00Z", route: "coding", model: "qwen2.5-coder:3b", route_confidence: 0.9, route_latency_ms: 400, is_recent: true, is_current_prompt: false },
  ],
  latest_context_package: { id: 1, expert: "coding", expert_name: "Coding Expert", model: "qwen2.5-coder:3b", router_model: "qwen3:0.6b", summary_included: true, summary_text: "The user is building a projectile calculator.", summary_through_message_id: 12, memory_ids: ["language"], memory_items: [{ id: "language", key: "project.language", text: "Language = Java 21", source_message_id: 12, updated_at: "2026-09-20T10:08:00Z", topic: "calculator", status: "current" }], current_goal: "Add JUnit tests", recent_message_ids: [12], recent_messages: [{ id: 12, role: "user", content: "Use Java 21.", created_at: "2026-09-20T10:08:00Z" }], current_message_id: 12, current_prompt: "Use Java 21.", response_message_id: 13, approx_context_size: 321, context_analysis: { topic: "calculator", requires_history: true, requires_summary: true, reference_detected: false, recent_turns_needed: 1 }, created_at: "2026-09-20T10:09:00Z" },
  context_settings: {
    shared_context_enabled: true,
    recent_context_enabled: true,
    structured_memory_enabled: true,
    rolling_summary_enabled: true,
    reference_resolution_enabled: true,
    smart_context_analysis_enabled: true,
    historical_changes_enabled: true,
    effective: {
      shared_context_enabled: true,
      recent_context_enabled: true,
      structured_memory_enabled: true,
      rolling_summary_enabled: true,
      reference_resolution_enabled: true,
      smart_context_analysis_enabled: true,
      historical_changes_enabled: true,
    },
  },
  latest_maintenance: null,
  timeline: [{ id: "message-12", type: "MESSAGE", title: "Message #12", detail: "Use Java 21.", created_at: "2026-09-20T10:08:00Z", message_id: 12, node_id: "message-12" }],
  storage: { database: "SQLite", database_name: "codemesh.db", current_session_id: "session-1", tables: [{ name: "messages", columns: ["id", "content"], row_count: 2, truncated: false, rows: [{ id: "12", values: { id: 12, session_id: "session-1", content: "Use Java 21." } }] }, { name: "memory_events", columns: ["id"], row_count: 0, truncated: false, rows: [] }] },
};

const row = (id: string) => document.querySelector<HTMLElement>(`[data-row="${id}"]`)!;
const details = () => screen.getByRole("complementary", { name: "Details" });

function renderMesh(overrides: Partial<Parameters<typeof ContextMeshOverlay>[0]> = {}) {
  const props = { data: mesh, loading: false, error: null, onClose: vi.fn(), onRefresh: vi.fn().mockResolvedValue(null), ...overrides };
  return { props, ...render(<ContextMeshOverlay {...props} />) };
}

describe("ContextMeshOverlay", () => {
  beforeEach(() => vi.resetAllMocks());

  it("stays open while moving between its four views and closes on Escape", () => {
    const { props } = renderMesh();
    expect(screen.getByRole("heading", { name: "Context Mesh" })).toBeInTheDocument();
    expect(screen.getByText("Projectile Calculator")).toBeInTheDocument();
    expect(screen.getByRole("tabpanel")).toHaveAccessibleName("Map");

    fireEvent.click(screen.getByRole("tab", { name: "Last answer" }));
    expect(screen.getByText("Your question")).toBeInTheDocument();
    expect(screen.getByText(/was given 321 characters/)).toBeInTheDocument();
    expect(screen.queryByText(/system prompt/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Timeline" }));
    expect(screen.getByText("Message #12")).toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole("tablist"), { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "Storage" })).toHaveFocus();
    expect(screen.getByText(/rows in codemesh\.db, read only/)).toBeInTheDocument();
    expect(props.onClose).not.toHaveBeenCalled();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(props.onClose).toHaveBeenCalledOnce();
  });

  it("shows where a selected note came from and leads back to that message", () => {
    renderMesh();
    fireEvent.click(row("memory-language"));
    expect(row("memory-language")).toHaveAttribute("aria-pressed", "true");
    expect(within(details()).getByRole("heading", { name: "Decision" })).toBeInTheDocument();
    expect(within(details()).getByText("From message #12")).toBeInTheDocument();
    expect(row("message-12")).not.toHaveClass("dimmed");
    expect(row("message-13")).toHaveClass("dimmed");

    fireEvent.click(screen.getByRole("button", { name: "Show source" }));
    expect(row("message-12")).toHaveAttribute("aria-pressed", "true");
    expect(row("message-12")).toHaveFocus();
    expect(within(details()).getByText("Use Java 21.")).toBeInTheDocument();
  });

  it("corrects and forgets a note, then loads the changed chat", async () => {
    const { props } = renderMesh();
    fireEvent.click(row("memory-language"));
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Edit decision" }), { target: { value: "Language = Java 25" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(props.onRefresh).toHaveBeenCalledOnce());
    expect(api.editNote).toHaveBeenCalledExactlyOnceWith("session-1", "language", "Language = Java 25");

    fireEvent.click(await screen.findByRole("button", { name: "Forget" }));
    await waitFor(() => expect(api.deleteNote).toHaveBeenCalledExactlyOnceWith("session-1", "language"));
    expect(await screen.findByRole("heading", { name: "How to read this" })).toBeInTheDocument();
  });

  it("keeps the text of an edit that could not be saved", async () => {
    api.setGoal.mockRejectedValue(new Error("The memory is being rebuilt. Try again soon."));
    const { props } = renderMesh();
    fireEvent.click(row("goal"));
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Edit goal" }), { target: { value: "Ship it" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("being rebuilt");
    expect(screen.getByRole("textbox", { name: "Edit goal" })).toHaveValue("Ship it");
    expect(props.onRefresh).not.toHaveBeenCalled();
  });

  it("opens a timeline entry's message on the map", () => {
    renderMesh();
    fireEvent.click(screen.getByRole("tab", { name: "Timeline" }));
    fireEvent.click(screen.getByRole("button", { name: "Show message #12 on the map" }));
    expect(screen.getByRole("tab", { name: "Map" })).toHaveAttribute("aria-selected", "true");
    expect(row("message-12")).toHaveAttribute("aria-pressed", "true");
  });

  it("opens a stored row in full", () => {
    renderMesh();
    fireEvent.click(screen.getByRole("tab", { name: "Storage" }));
    fireEvent.click(screen.getByRole("button", { name: "Open row 12" }));
    expect(within(screen.getByRole("complementary", { name: "Row details" })).getByText("session-1")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^memory_events/ }));
    expect(screen.getByText("This chat has no rows here.")).toBeInTheDocument();
    expect(screen.queryByRole("complementary", { name: "Row details" })).not.toBeInTheDocument();
  });

  it("moves focus into the modal, traps Tab, and restores focus to its opener", () => {
    const opener = document.createElement("button");
    document.body.append(opener);
    opener.focus();
    const { unmount } = renderMesh();
    expect(screen.getByRole("button", { name: "Close Context Mesh" })).toHaveFocus();

    const dialog = screen.getByRole("dialog");
    const focusable = [...dialog.querySelectorAll<HTMLElement>('button:not([disabled]), input:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])')];
    focusable[focusable.length - 1]!.focus();
    fireEvent.keyDown(focusable[focusable.length - 1]!, { key: "Tab" });
    expect(focusable[0]).toHaveFocus();
    expect(dialog).toContainElement(document.activeElement as HTMLElement);

    unmount();
    expect(opener).toHaveFocus();
    opener.remove();
  });

  it("finds rows, and can hide everything else", () => {
    renderMesh();
    const search = screen.getByRole("searchbox", { name: "Search Context Mesh" });
    expect(screen.getByRole("checkbox", { name: "Matches only" })).toBeDisabled();
    const all = document.querySelectorAll("[data-row]").length;
    fireEvent.change(search, { target: { value: "Java 21" } });
    expect(document.querySelectorAll("[data-row]")).toHaveLength(all);
    fireEvent.click(screen.getByRole("checkbox", { name: "Matches only" }));
    const left = [...document.querySelectorAll("[data-row]")];
    expect(left.length).toBeGreaterThan(0);
    expect(left.length).toBeLessThan(all);
    expect(left.every((item) => item.classList.contains("match"))).toBe(true);
    fireEvent.change(search, { target: { value: "nothing matches this" } });
    expect(screen.getByText("Nothing matches “nothing matches this”.")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("0 matches");
  });

  it("explains an empty chat, and offers another try after a failure", () => {
    const { props, rerender } = renderMesh({ data: null });
    expect(screen.getByRole("heading", { name: "Nothing to show yet" })).toBeInTheDocument();
    rerender(<ContextMeshOverlay {...props} error="The backend did not answer." />);
    expect(screen.getByRole("alert")).toHaveTextContent("did not answer");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(props.onRefresh).toHaveBeenCalledOnce();
  });
});
