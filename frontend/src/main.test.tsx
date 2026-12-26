import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ themeSeenAtRender: undefined as string | undefined, colorSchemeSeenAtRender: "" }));
vi.mock("react-dom/client", () => ({ createRoot: () => ({ render: () => { state.themeSeenAtRender = document.documentElement.dataset.theme; state.colorSchemeSeenAtRender = document.documentElement.style.colorScheme; } }) }));
vi.mock("./App", () => ({ default: () => null }));

describe("theme bootstrap", () => {
  beforeEach(() => {
    state.themeSeenAtRender = undefined;
    state.colorSchemeSeenAtRender = "";
    document.documentElement.removeAttribute("data-theme");
    document.documentElement.style.removeProperty("color-scheme");
    document.body.innerHTML = '<div id="root"></div>';
    Object.defineProperty(window, "localStorage", { configurable: true, value: { getItem: () => "light" } });
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true }));
  });

  it("sets the saved theme and color scheme before React renders", async () => {
    vi.resetModules();
    await import("./main");
    expect(state.themeSeenAtRender).toBe("light");
    expect(state.colorSchemeSeenAtRender).toBe("light");
  });
});
