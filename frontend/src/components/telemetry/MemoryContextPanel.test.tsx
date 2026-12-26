import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SessionContext } from "../../api/types";

const api = vi.hoisted(() => ({ getSessionContext: vi.fn(), addNote: vi.fn(), editNote: vi.fn(), deleteNote: vi.fn(), setGoal: vi.fn(), deleteTopic: vi.fn(), rebuildContext: vi.fn() }));
vi.mock("../../api/client", () => ({ api }));

import { MemoryContextPanel } from "./MemoryContextPanel";

const context: SessionContext = {
  summary: "The user is building a local Java projectile calculator.",
  memory: {
    facts: [
      {
        id: "gravity",
        text: "Gravity is 9.81 m/s².",
        source_message_id: 1,
        updated_at: "2026-09-20T10:00:00Z",
        topic: "physics",
      },
    ],
    decisions: [
      {
        id: "language",
        text: "Use Java 21.",
        source_message_id: 2,
        updated_at: "2026-09-20T10:01:00Z",
        topic: "implementation",
      },
    ],
    constraints: [
      {
        id: "offline",
        text: "The application must work offline.",
        source_message_id: 3,
        updated_at: "2026-09-20T10:02:00Z",
        topic: "runtime",
      },
    ],
    preferences: [],
    current_goal: "Implement input validation.",
    open_tasks: [
      {
        id: "tests",
        text: "Add unit tests.",
        source_message_id: 4,
        updated_at: "2026-09-20T10:03:00Z",
        topic: "quality",
      },
    ],
    topics: ["projectile motion", "Java"],
  },
  recent_context_turns: 6,
  summary_through_message_id: 12,
  current_topic: "projectile calculator",
  last_updated: "2026-09-20T10:03:00Z",
  version: 3,
  router_model: "qwen3:0.6b",
  last_memory_model: "qwen3:0.6b",
  last_summary_model: "qwen3:0.6b",
};

const withMemory = (memory: Partial<SessionContext["memory"]>): SessionContext => ({ ...context, memory: { ...context.memory, ...memory } });

describe("MemoryContextPanel", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    api.getSessionContext.mockResolvedValue(context);
  });

  it("shows everything the chat remembers, with the message each note came from", async () => {
    render(<MemoryContextPanel sessionId="session-1" />);

    expect(await screen.findByText(context.summary)).toBeInTheDocument();
    expect(api.getSessionContext).toHaveBeenCalledExactlyOnceWith("session-1");
    for (const text of ["Implement input validation.", "Use Java 21.", "The application must work offline.", "Add unit tests.", "projectile motion"]) expect(screen.getByText(text)).toBeInTheDocument();
    expect(screen.getByText("From message #2")).toBeInTheDocument();
    expect(screen.getByText("Covers the chat up to message #12.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Preferences" })).not.toBeInTheDocument(); // there are none
  });

  it("corrects a wrong note", async () => {
    api.editNote.mockResolvedValue(withMemory({ decisions: [{ ...context.memory.decisions[0]!, text: "Use Java 25." }] }));
    render(<MemoryContextPanel sessionId="session-1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Use Java 21." }));
    const field = screen.getByRole("textbox", { name: "Edit Use Java 21." });
    expect(field).toHaveValue("Use Java 21.");
    fireEvent.change(field, { target: { value: " Use Java 25. " } });
    fireEvent.keyDown(field, { key: "Enter" });

    await waitFor(() => expect(screen.queryByRole("textbox", { name: /^Edit/ })).not.toBeInTheDocument());
    expect(screen.getByText("Use Java 25.")).toBeInTheDocument();
    expect(api.editNote).toHaveBeenCalledExactlyOnceWith("session-1", "language", "Use Java 25.");
  });

  it("closes an edit on Escape without closing the panel, and keeps the text of a failed save", async () => {
    api.editNote.mockRejectedValue(new Error("That note no longer exists."));
    const outside = vi.fn();
    window.addEventListener("keydown", outside);
    render(<MemoryContextPanel sessionId="session-1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Use Java 21." }));
    fireEvent.change(screen.getByRole("textbox", { name: "Edit Use Java 21." }), { target: { value: "Use Kotlin." } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("no longer exists");
    expect(screen.getByRole("textbox", { name: "Edit Use Java 21." })).toHaveValue("Use Kotlin.");

    fireEvent.keyDown(screen.getByRole("textbox", { name: "Edit Use Java 21." }), { key: "Escape" });
    window.removeEventListener("keydown", outside);
    expect(outside).not.toHaveBeenCalled();
    expect(screen.getByText("Use Java 21.")).toBeInTheDocument();
  });

  it("forgets a note, the goal and a topic", async () => {
    api.deleteNote.mockResolvedValue(withMemory({ facts: [] }));
    api.setGoal.mockResolvedValue(withMemory({ facts: [], current_goal: null }));
    api.deleteTopic.mockResolvedValue(withMemory({ facts: [], current_goal: null, topics: ["Java"] }));
    render(<MemoryContextPanel sessionId="session-1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Forget Gravity is 9.81 m/s²." }));
    await waitFor(() => expect(screen.queryByText("Gravity is 9.81 m/s².")).not.toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Forget goal" }));
    await waitFor(() => expect(screen.queryByText("Implement input validation.")).not.toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Forget topic projectile motion" }));
    await waitFor(() => expect(screen.queryByText("projectile motion")).not.toBeInTheDocument());

    expect(api.deleteNote).toHaveBeenCalledWith("session-1", "gravity");
    expect(api.setGoal).toHaveBeenCalledWith("session-1", null);
    expect(api.deleteTopic).toHaveBeenCalledWith("session-1", "projectile motion");
  });

  it("adds a note of the chosen kind and empties the form", async () => {
    api.addNote.mockResolvedValue(withMemory({ preferences: [{ id: "new", text: "Short answers.", source_message_id: null, updated_at: "", topic: null }] }));
    render(<MemoryContextPanel sessionId="session-1" />);
    fireEvent.change(await screen.findByRole("combobox", { name: "Kind of note" }), { target: { value: "preferences" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Add something to remember" }), { target: { value: "Short answers." } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    const note = (await screen.findByText("Added by you")).closest("p")!;
    expect(within(note).getByText(/Short answers\./)).toBeInTheDocument();
    expect(api.addNote).toHaveBeenCalledExactlyOnceWith("session-1", "preferences", "Short answers.");
    expect(screen.getByRole("textbox", { name: "Add something to remember" })).toHaveValue("");
  });

  it("warns before a rebuild replaces the user's own edits", async () => {
    api.rebuildContext.mockResolvedValue({ ...context, summary: "A new summary." });
    render(<MemoryContextPanel sessionId="session-1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Rebuild from the chat" }));
    expect(screen.getByText(/replaces your own edits/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Keep as it is" })).toHaveFocus();
    expect(api.rebuildContext).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Rebuild" }));
    expect(await screen.findByText("A new summary.")).toBeInTheDocument();
  });

  it("explains when there is no chat yet, and asks the backend for nothing", () => {
    render(<MemoryContextPanel sessionId={null} />);
    expect(screen.getByText(/Send a first message/)).toBeInTheDocument();
    expect(api.getSessionContext).not.toHaveBeenCalled();
  });
});
