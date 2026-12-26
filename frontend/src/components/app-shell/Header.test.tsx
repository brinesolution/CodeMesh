import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Header } from "./Header";

describe("Header appearance control", () => {
  it("exposes the current day/night state and an accessible action", () => {
    const onToggleTheme = vi.fn();
    const onUseSystemTheme = vi.fn();
    const { rerender } = render(<Header mode="auto" online={true} theme="dark" themePreference="dark" onToggleTheme={onToggleTheme} onUseSystemTheme={onUseSystemTheme} onMenu={() => undefined} onTelemetry={() => undefined} />);
    const toggle = screen.getByRole("button", { name: "Switch to day mode" });
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(toggle);
    expect(onToggleTheme).toHaveBeenCalledOnce();
    fireEvent.click(screen.getByRole("button", { name: "Use system appearance" }));
    expect(onUseSystemTheme).toHaveBeenCalledOnce();

    rerender(<Header mode="auto" online={true} theme="light" themePreference="system" onToggleTheme={onToggleTheme} onUseSystemTheme={onUseSystemTheme} onMenu={() => undefined} onTelemetry={() => undefined} />);
    expect(screen.getByRole("button", { name: "Switch to night mode" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByRole("button", { name: "Use system appearance" })).not.toBeInTheDocument();
  });
});
