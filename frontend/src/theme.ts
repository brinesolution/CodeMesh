import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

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

const BROWSER_CHROME_COLOR: Record<EffectiveTheme, string> = { dark: "#171a1f", light: "#ffffff" };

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

/** The user's choice and the theme it leads to. "system" follows the operating system while the page is open. */
export function useTheme(): { preference: ThemePreference; setPreference: (next: ThemePreference) => void } {
  const [preference, setChoice] = useState<ThemePreference>(readThemePreference);
  const [systemTheme, setSystemTheme] = useState<EffectiveTheme>(readSystemTheme);

  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const update = () => setSystemTheme(media.matches ? "dark" : "light");
    update();
    media.addEventListener?.("change", update);
    return () => media.removeEventListener?.("change", update);
  }, []);

  useEffect(() => {
    applyTheme(document.documentElement, preference === "system" ? systemTheme : preference);
  }, [preference, systemTheme]);

  const setPreference = useCallback((next: ThemePreference) => {
    setChoice(next);
    try {
      if (next === "system") window.localStorage.removeItem(THEME_STORAGE_KEY);
      else window.localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch { /* Storage is blocked; the choice still applies for this visit. */ }
  }, []);

  return { preference, setPreference };
}
