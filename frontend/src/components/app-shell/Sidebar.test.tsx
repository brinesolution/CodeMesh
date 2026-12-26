import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Sidebar } from "./Sidebar";

const session = { id: "one", title: "Trip plan", created_at: "", updated_at: "", preferred_mode: "auto" as const };

function renderSidebar(sessions = [session]) {
  const onDelete = vi.fn();
  const onSelect = vi.fn();
  render(<Sidebar sessions={sessions} activeId="one" open={false} onNew={vi.fn()} onSelect={onSelect} onDelete={onDelete} onClose={vi.fn()} />);
  return { onDelete, onSelect };
}

describe("Sidebar", () => {
  it("does not make an offline backend look like an empty history", () => {
    const view = (offline: boolean) => <Sidebar sessions={[]} activeId={null} open={false} offline={offline} onNew={vi.fn()} onSelect={vi.fn()} onDelete={vi.fn()} onClose={vi.fn()} />;
    const { rerender } = render(view(true));
    expect(screen.getByText("Chats cannot be loaded while the backend is offline.")).toBeInTheDocument();
    rerender(view(false));
    expect(screen.getByText("Your chats will appear here.")).toBeInTheDocument();
  });

  it("asks before it deletes a chat", () => {
    const { onDelete, onSelect } = renderSidebar();

    fireEvent.click(screen.getByRole("button", { name: "Delete Trip plan" }));
    expect(onDelete).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Keep" })).toHaveFocus();

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(onDelete).toHaveBeenCalledExactlyOnceWith("one");
    expect(onSelect).not.toHaveBeenCalled();
  });

  it("keeps the chat on Keep and on Escape", () => {
    const { onDelete } = renderSidebar();

    fireEvent.click(screen.getByRole("button", { name: "Delete Trip plan" }));
    fireEvent.click(screen.getByRole("button", { name: "Keep" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete Trip plan" }));
    fireEvent.keyDown(screen.getByRole("button", { name: "Keep" }), { key: "Escape" });

    expect(screen.getByRole("button", { name: "Trip plan" })).toBeInTheDocument();
    expect(onDelete).not.toHaveBeenCalled();
  });

  it("finds a chat by its title once there are many", () => {
    const { onSelect } = renderSidebar(Array.from({ length: 9 }, (_, index) => ({ ...session, id: `${index}`, title: `Chat number ${index}` })));
    fireEvent.change(screen.getByRole("searchbox", { name: "Find a chat" }), { target: { value: "NUMBER 7" } });
    expect(screen.queryByRole("button", { name: "Chat number 1" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Chat number 7" }));
    expect(onSelect).toHaveBeenCalledExactlyOnceWith("7");

    fireEvent.change(screen.getByRole("searchbox", { name: "Find a chat" }), { target: { value: "nothing like it" } });
    expect(screen.getByText("No chat has that in its title.")).toBeInTheDocument();
  });

  it("does not offer a search for a single chat", () => {
    renderSidebar();
    expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
  });
});
