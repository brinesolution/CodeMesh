import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ContextSettingsResponse } from "../../api/types";

const api = vi.hoisted(() => ({ getContextSettings: vi.fn(), updateContextSettings: vi.fn(), resetContextSettings: vi.fn() }));
vi.mock("../../api/client", () => ({ api }));

import { ContextIntelligenceSettings } from "./ContextIntelligenceSettings";

const defaults: ContextSettingsResponse = {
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
};

describe("ContextIntelligenceSettings", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    api.getContextSettings.mockResolvedValue(defaults);
  });

  it("shows every stored switch", async () => {
    render(<ContextIntelligenceSettings />);
    expect(await screen.findAllByRole("switch")).toHaveLength(7);
    for (const control of screen.getAllByRole("switch")) expect(control).toBeChecked();
  });

  it("keeps the other switches' positions when shared context is off, and says they have no effect", async () => {
    const off = Object.fromEntries(Object.keys(defaults.effective).map((key) => [key, false])) as unknown as ContextSettingsResponse["effective"];
    api.getContextSettings.mockResolvedValue({ ...defaults, shared_context_enabled: false, effective: off });
    render(<ContextIntelligenceSettings />);

    expect(await screen.findByRole("switch", { name: "Shared context" })).not.toBeChecked();
    expect(screen.getByRole("switch", { name: "Memory notes" })).toBeChecked();
    expect(screen.getByText(/the switches below have no effect/)).toBeInTheDocument();
  });

  it("saves a switch, shows what the backend stored, and restores the defaults", async () => {
    api.updateContextSettings.mockResolvedValue({ ...defaults, rolling_summary_enabled: false });
    api.resetContextSettings.mockResolvedValue(defaults);
    render(<ContextIntelligenceSettings />);

    fireEvent.click(await screen.findByRole("switch", { name: "Summary" }));
    expect(api.updateContextSettings).toHaveBeenCalledExactlyOnceWith({ rolling_summary_enabled: false });
    await waitFor(() => expect(screen.getByRole("switch", { name: "Summary" })).not.toBeChecked());
    fireEvent.click(screen.getByRole("button", { name: "Restore defaults" }));
    await waitFor(() => expect(screen.getByRole("switch", { name: "Summary" })).toBeChecked());
  });

  it("does not move a switch that could not be saved", async () => {
    api.updateContextSettings.mockRejectedValue(new Error("The settings could not be stored."));
    render(<ContextIntelligenceSettings />);
    fireEvent.click(await screen.findByRole("switch", { name: "Summary" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be stored");
    expect(screen.getByRole("switch", { name: "Summary" })).toBeChecked();
  });
});
