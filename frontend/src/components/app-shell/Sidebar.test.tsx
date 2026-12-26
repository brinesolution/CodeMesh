import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { RuntimeStatus } from "../../lib/useRuntimeStatus";
import { Sidebar } from "./Sidebar";

const session = { id: "one", title: "Trip plan", created_at: "", updated_at: "", preferred_mode: "auto" as const };
const offline: RuntimeStatus = { state: "ollama-offline", label: "Ollama offline", problem: "Start Ollama.", missingModels: [] };

function renderSidebar() {
  const onDelete = vi.fn();
  const onSelect = vi.fn();
  render(<Sidebar sessions={[session]} activeId="one" open={false} status={offline} onNew={vi.fn()} onSelect={onSelect} onDelete={onDelete} onClose={vi.fn()} onTelemetry={vi.fn()} onContextMesh={vi.fn()} />);
  return { onDelete, onSelect };
}

describe("Sidebar", () => {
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

  it("shows what is actually wrong", () => {
    renderSidebar();
    expect(screen.getByText("Ollama offline")).toBeInTheDocument();
  });
});
