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

  it("names the expert that wrote a reloaded answer and opens its routing details on request", () => {
    render(<MessageBubble message={{ id: 1, role: "assistant", content: "Hello", route: "coding", model: "qwen2.5-coder:3b", route_confidence: 0.98, route_latency_ms: 640, generation_latency_ms: 2400 }} routerModel="qwen3:0.6b" />);

    expect(screen.getByRole("article")).toHaveAttribute("data-expert", "coding");
    expect(screen.getByText("Coding Expert")).toBeInTheDocument();
    const toggle = screen.getByRole("button", { name: "Chosen by Auto, 98% sure" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("qwen3:0.6b")).not.toBeInTheDocument();
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("qwen3:0.6b")).toBeInTheDocument();
    expect(screen.getByText("640 ms")).toBeInTheDocument();
    expect(screen.getByText("2.4 s")).toBeInTheDocument();
  });

  it("does not credit the router with a choice the user made", () => {
    render(<MessageBubble message={{ id: 1, role: "assistant", content: "Hello", route: "stem", model: "m", route_confidence: 1, route_latency_ms: 0 }} />);
    expect(screen.getByRole("button", { name: "Chosen by you" })).toBeInTheDocument();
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
