import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { RouteData } from "../../api/types";
import { MessageBubble } from "./MessageBubble";

const route: RouteData = {
  mode: "auto",
  expert: "stem",
  confidence: 1,
  reason: "Test route",
  router_model: "qwen3:0.6b",
  latency_ms: 10,
  expert_name: "Math & Science Expert",
  expert_model: "qwen3:1.7b",
  expert_model_label: "Qwen3 1.7B",
};

describe("MessageBubble model identity", () => {
  it("shows the persisted model beside CodeMesh after a conversation is reloaded", () => {
    const { container } = render(<MessageBubble message={{ id: 1, role: "assistant", content: "Hello", model: "smollm2:1.7b" }} />);

    expect(container.querySelector(".message-meta")?.textContent).toContain("CodeMesh");
    expect(container.querySelector(".message-meta")?.textContent).toContain("SmolLM2 1.7B");
  });

  it("uses the live route model while the assistant response is streaming", () => {
    const { container } = render(<MessageBubble message={{ id: "streaming", role: "assistant", content: "Working on it", transient: true, route_data: route }} />);

    expect(container.querySelector(".message-meta")?.textContent).toContain("Math & Science Expert");
    expect(container.querySelector(".message-meta")?.textContent).toContain("Qwen3 1.7B");
  });
});

describe("MessageBubble incomplete answers", () => {
  const answer = { id: 1, role: "assistant" as const, content: "Half", route: "coding", model: "m" };

  it("offers to continue an answer that hit the length limit", () => {
    const onContinue = vi.fn();
    render(<MessageBubble message={{ ...answer, validation_status: "truncated" }} onContinue={onContinue} />);
    expect(screen.getByRole("note")).toHaveTextContent("length limit");
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(onContinue).toHaveBeenCalledOnce();
  });

  it("marks an interrupted answer, and says nothing about a complete one", () => {
    const { rerender } = render(<MessageBubble message={{ ...answer, validation_status: "interrupted" }} />);
    expect(screen.getByRole("note")).toHaveTextContent("stopped before it was finished");
    rerender(<MessageBubble message={{ ...answer, validation_status: "valid" }} />);
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  it("explains a failed automatic check", () => {
    render(<MessageBubble message={{ ...answer, validation_data: { kind: "stem_check", status: "invalid", detail: "2 + 2 = 5 (computed 4)." } }} />);
    expect(screen.getByRole("note")).toHaveTextContent("possible mistake. 2 + 2 = 5 (computed 4).");
  });
});
