import { useSyncExternalStore } from "react";

export type ThemePreference = "system" | "light" | "dark";
export type EffectiveTheme = Exclude<ThemePreference, "system">;

export const THEME_STORAGE_KEY = "codemesh-theme-preference";

export function readThemePreference(): ThemePreference {
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (stored === "light" || stored === "dark") return stored;
  } catch { /* Use the operating system setting when storage is unavailable. */ }
  return "system";
}

export function readSystemTheme(): EffectiveTheme {
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

const BROWSER_CHROME_COLOR: Record<EffectiveTheme, string> = { dark: "#0b0f14", light: "#f4f7fb" };

export function applyTheme(root: HTMLElement, theme: EffectiveTheme): void {
  root.dataset.theme = theme;
  root.style.colorScheme = theme;
  // Keep the browser/OS chrome in step with the effective palette, not just the OS preference.
  root.ownerDocument.querySelector('meta[name="theme-color"]')?.setAttribute("content", BROWSER_CHROME_COLOR[theme]);
}

export function initializeTheme(root: HTMLElement = document.documentElement): { preference: ThemePreference; theme: EffectiveTheme } {
  const preference = readThemePreference();
  const systemTheme = readSystemTheme();
  const theme = preference === "system" ? systemTheme : preference;
  applyTheme(root, theme);
  return { preference, theme };
}

function subscribeToDocumentTheme(onChange: () => void): () => void {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  return () => observer.disconnect();
}

/** The palette currently on screen, for content that cannot be themed with CSS variables. */
export function useDocumentTheme(): EffectiveTheme {
  return useSyncExternalStore(subscribeToDocumentTheme, () => (document.documentElement.dataset.theme === "light" ? "light" : "dark"));
}
