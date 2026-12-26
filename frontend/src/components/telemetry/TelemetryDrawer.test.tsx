import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { TelemetryDrawer } from "./TelemetryDrawer";

vi.mock("./MemoryContextPanel", () => ({ MemoryContextPanel: () => <div>memory panel</div> }));
vi.mock("./ModelConfigurationPanel", () => ({ ModelConfigurationPanel: () => <div>models panel</div> }));
vi.mock("./ContextIntelligenceSettings", () => ({ ContextIntelligenceSettings: () => <div>settings panel</div> }));

function renderDrawer(overrides: Partial<Parameters<typeof TelemetryDrawer>[0]> = {}) {
  const props = {
    open: true, system: null, modelConfiguration: null, modelError: null, modelsLoading: false, savingModelRole: null, resettingModels: false,
    onRefreshModels: vi.fn(), onAssignModel: vi.fn(), onResetModels: vi.fn(),
    contextSettings: null, contextSettingsError: null, contextSettingsLoading: false, savingContextKey: null, resettingContext: false,
    onRefreshContextSettings: vi.fn(), onToggleContextSetting: vi.fn(), onResetContextSettings: vi.fn(),
    sessionId: null, sessionContext: null, contextError: null, contextLoading: false, onRefreshContext: vi.fn(), onClose: vi.fn(),
    ...overrides,
  };
  return { props, ...render(<TelemetryDrawer {...props} />) };
}

describe("TelemetryDrawer keyboard behavior", () => {
  it("is a modal dialog that takes focus, closes on Escape, and restores focus to its opener", () => {
    const opener = document.createElement("button");
    document.body.append(opener);
    opener.focus();
    const { props, unmount } = renderDrawer();
    expect(screen.getByRole("dialog", { name: "System telemetry" })).toHaveAttribute("aria-modal", "true");
    expect(screen.getByRole("button", { name: "Close telemetry" })).toHaveFocus();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(props.onClose).toHaveBeenCalledOnce();
    unmount();
    expect(opener).toHaveFocus();
    opener.remove();
  });

  it("keeps Tab inside the dialog", () => {
    renderDrawer();
    const tabs = screen.getAllByRole("tab");
    const last = [...screen.getByRole("dialog").querySelectorAll<HTMLElement>("button:not([disabled]), [tabindex]:not([tabindex='-1'])")].pop()!;
    last.focus();
    fireEvent.keyDown(last, { key: "Tab" });
    expect(screen.getByRole("button", { name: "Close telemetry" })).toHaveFocus();
    expect(tabs.length).toBe(3);
  });

  it("exposes complete tab semantics with arrow-key navigation", () => {
    const { props } = renderDrawer();
    const tablist = screen.getByRole("tablist");
    const [overview, models] = screen.getAllByRole("tab");
    expect(overview).toHaveAttribute("aria-selected", "true");
    expect(models).toHaveAttribute("aria-selected", "false");
    expect(screen.getByRole("tabpanel")).toHaveAttribute("aria-labelledby", overview!.id);
    fireEvent.keyDown(tablist, { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "Models" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Models" })).toHaveFocus();
    expect(props.onRefreshModels).toHaveBeenCalledOnce();
    fireEvent.keyDown(tablist, { key: "ArrowLeft" });
    expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(tablist, { key: "End" });
    expect(screen.getByRole("tab", { name: "Context" })).toHaveAttribute("aria-selected", "true");
    expect(props.onRefreshContext).toHaveBeenCalled();
  });
});
