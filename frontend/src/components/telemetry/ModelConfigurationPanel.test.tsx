import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ModelConfiguration } from "../../api/types";
import { ModelConfigurationPanel } from "./ModelConfigurationPanel";

const configuration: ModelConfiguration = {
  ollama_reachable: true,
  available_models: [
    { name: "qwen3:0.6b", size_bytes: 600, digest: null },
    { name: "smollm2:1.7b", size_bytes: 1700, digest: null },
    { name: "qwen3:1.7b", size_bytes: 1700, digest: null },
    { name: "qwen2.5-coder:3b", size_bytes: 3000, digest: null },
    { name: "phi4-mini", size_bytes: 4000, digest: null },
  ],
  models: [],
  assignments: {
    router: "qwen3:0.6b",
    conversation: "smollm2:1.7b",
    stem: "qwen3:1.7b",
    coding: "qwen2.5-coder:3b",
  },
  defaults: {
    router: "qwen3:0.6b",
    conversation: "smollm2:1.7b",
    stem: "qwen3:1.7b",
    coding: "qwen2.5-coder:3b",
  },
  active_model: null,
};

describe("ModelConfigurationPanel", () => {
  const actions = { onRefresh: vi.fn(), onAssign: vi.fn(), onReset: vi.fn() };

  it("offers every installed model for each role and emits the choice", () => {
    render(<ModelConfigurationPanel configuration={configuration} error={null} busy={false} {...actions} />);

    expect(screen.getByLabelText("Router model")).toHaveValue("qwen3:0.6b");
    expect(screen.getAllByRole("option", { name: "phi4-mini · 3.9 KB" })).toHaveLength(4);
    fireEvent.change(screen.getByLabelText("Coding model"), { target: { value: "phi4-mini" } });

    expect(actions.onAssign).toHaveBeenCalledExactlyOnceWith("coding", "phi4-mini");
  });

  it("marks a chosen model that is not installed", () => {
    render(<ModelConfigurationPanel configuration={{ ...configuration, assignments: { ...configuration.assignments, stem: "gone:1b" } }} error={null} busy={false} {...actions} />);
    expect(screen.getByLabelText("Math & Science model")).toHaveDisplayValue("gone:1b (not installed)");
    expect(screen.getAllByText(/not installed/)).toHaveLength(1);
  });

  it("tells a stopped Ollama from one without models", () => {
    const empty = { ...configuration, available_models: [] };
    const { rerender } = render(<ModelConfigurationPanel configuration={{ ...empty, ollama_reachable: false }} error={null} busy={false} {...actions} />);
    expect(screen.getByText(/Ollama is not running/)).toBeInTheDocument();
    rerender(<ModelConfigurationPanel configuration={empty} error={null} busy={false} {...actions} />);
    expect(screen.getByText(/has no models yet/)).toBeInTheDocument();
  });
});
