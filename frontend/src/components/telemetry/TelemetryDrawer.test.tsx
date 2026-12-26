import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { TelemetryDrawer } from "./TelemetryDrawer";

vi.mock("./OverviewPanel", () => ({ OverviewPanel: () => <div>overview panel</div> }));
vi.mock("./MemoryContextPanel", () => ({ MemoryContextPanel: ({ sessionId }: { sessionId: string | null }) => <div>memory of {sessionId}</div> }));
vi.mock("./ModelConfigurationPanel", () => ({ ModelConfigurationPanel: () => <div>models panel</div> }));
vi.mock("./ContextIntelligenceSettings", () => ({ ContextIntelligenceSettings: () => <div>settings panel</div> }));

function renderDrawer(overrides: Partial<Parameters<typeof TelemetryDrawer>[0]> = {}) {
  const props = { sessionId: "one", models: { data: null, error: null, busy: false, refresh: vi.fn(), run: vi.fn() }, onAssignModel: vi.fn(), onResetModels: vi.fn(), onClose: vi.fn(), ...overrides };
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
    const last = [...screen.getByRole("dialog").querySelectorAll<HTMLElement>("button:not([disabled]), [tabindex]:not([tabindex='-1'])")].pop()!;
    last.focus();
    fireEvent.keyDown(last, { key: "Tab" });
    expect(screen.getByRole("button", { name: "Close telemetry" })).toHaveFocus();
  });

  it("exposes complete tab semantics with arrow-key navigation", () => {
    renderDrawer();
    const tablist = screen.getByRole("tablist");
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((tab) => tab.textContent)).toEqual(["Overview", "Models", "Memory", "Context"]);
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(tabs[1]).toHaveAttribute("aria-selected", "false");
    expect(screen.getByRole("tabpanel")).toHaveAttribute("aria-labelledby", tabs[0]!.id);
    fireEvent.keyDown(tablist, { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "Models" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Models" })).toHaveFocus();
    expect(screen.getByText("models panel")).toBeInTheDocument();
    fireEvent.keyDown(tablist, { key: "ArrowLeft" });
    expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(tablist, { key: "End" });
    expect(screen.getByText("settings panel")).toBeInTheDocument();
  });

  it("opens on the requested tab and shows the memory of the chat on screen", () => {
    renderDrawer({ initialTab: "memory" });
    expect(screen.getByText("memory of one")).toBeInTheDocument();
  });
});
