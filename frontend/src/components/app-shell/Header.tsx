import { Activity, Menu, Moon, Sun } from "lucide-react";

import type { Mode } from "../../api/types";
import { modeLabel } from "../../lib/format";
import type { RuntimeStatus } from "../../lib/useRuntimeStatus";
import { StatusLight } from "./StatusLight";

interface Props { mode: Mode; status: RuntimeStatus; theme: "light" | "dark"; themePreference: "system" | "light" | "dark"; onToggleTheme: () => void; onUseSystemTheme: () => void; onMenu: () => void; onTelemetry: () => void; }

export function Header({ mode, status, theme, themePreference, onToggleTheme, onUseSystemTheme, onMenu, onTelemetry }: Props) {
  return (
    <header className="topbar">
      <button type="button" className="icon-button mobile-only" onClick={onMenu} aria-label="Open sidebar"><Menu size={18} /></button>
      <div className="topbar-title"><h1>{modeLabel(mode)} workspace</h1><p>Ask, build, analyze — all on your local machine.</p></div>
      <div className="connection" title={status.problem ?? undefined}><StatusLight status={status} /></div>
      <button type="button" className="icon-button theme-toggle" onClick={onToggleTheme} aria-label={`Switch to ${theme === "dark" ? "day" : "night"} mode`} aria-pressed={theme === "dark"} title="Day and night appearance">{theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}</button>
      {themePreference !== "system" && <button type="button" className="system-theme-button" onClick={onUseSystemTheme} aria-label="Use system appearance" title="Use system appearance">System</button>}
      <button type="button" className="icon-button" onClick={onTelemetry} aria-label="Open system telemetry"><Activity size={18} /></button>
    </header>
  );
}

