import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { RuntimeStatus } from "../../lib/useRuntimeStatus";
import { Header } from "./Header";

const ready: RuntimeStatus = { state: "ready", label: "Ready", problem: null, missingModels: [] };

describe("Header", () => {
  it("names the chat on screen and offers light, system and dark", () => {
    const onThemeChange = vi.fn();
    const props = { title: "Trip plan", status: ready, onThemeChange, onMenu: vi.fn(), onContextMesh: vi.fn(), onTelemetry: vi.fn() };
    const { rerender } = render(<Header {...props} themePreference="system" />);

    expect(screen.getByRole("heading", { name: "Trip plan" })).toBeInTheDocument();
    expect(screen.getByRole("radiogroup", { name: "Theme" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Same as system" })).toBeChecked();
    fireEvent.click(screen.getByRole("radio", { name: "Dark" }));
    expect(onThemeChange).toHaveBeenCalledExactlyOnceWith("dark");

    rerender(<Header {...props} themePreference="dark" />);
    expect(screen.getByRole("radio", { name: "Dark" })).toBeChecked();
    fireEvent.click(screen.getByRole("radio", { name: "Light" }));
    expect(onThemeChange).toHaveBeenLastCalledWith("light");
  });

  it("opens the Context Mesh and the System panel", () => {
    const onContextMesh = vi.fn();
    const onTelemetry = vi.fn();
    render(<Header title="t" status={ready} themePreference="light" onThemeChange={vi.fn()} onMenu={vi.fn()} onContextMesh={onContextMesh} onTelemetry={onTelemetry} />);
    fireEvent.click(screen.getByRole("button", { name: "Open Context Mesh" }));
    fireEvent.click(screen.getByRole("button", { name: "Open system telemetry" }));
    expect(onContextMesh).toHaveBeenCalledOnce();
    expect(onTelemetry).toHaveBeenCalledOnce();
  });

  it("shows what is actually wrong", () => {
    const offline: RuntimeStatus = { state: "ollama-offline", label: "Ollama offline", problem: "Start Ollama.", missingModels: [] };
    render(<Header title="t" status={offline} themePreference="light" onThemeChange={vi.fn()} onMenu={vi.fn()} onContextMesh={vi.fn()} onTelemetry={vi.fn()} />);
    expect(screen.getByText("Ollama offline")).toHaveAttribute("title", "Start Ollama.");
  });
});
