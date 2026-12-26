import { Menu, Network, SlidersHorizontal } from "lucide-react";

import type { RuntimeStatus } from "../../lib/useRuntimeStatus";
import type { ThemePreference } from "../../theme";
import { StatusLight } from "./StatusLight";
import { ThemeSwitch } from "./ThemeSwitch";

interface Props {
  title: string;
  status: RuntimeStatus;
  themePreference: ThemePreference;
  onThemeChange: (next: ThemePreference) => void;
  onMenu: () => void;
  onContextMesh: () => void;
  onTelemetry: () => void;
}

export function Header({ title, status, themePreference, onThemeChange, onMenu, onContextMesh, onTelemetry }: Props) {
  return (
    <header className="topbar">
      <button type="button" className="icon-button mobile-only" onClick={onMenu} aria-label="Open sidebar"><Menu size={18} /></button>
      <h1 title={title}>{title}</h1>
      <StatusLight status={status} />
      <ThemeSwitch preference={themePreference} onChange={onThemeChange} />
      <button type="button" className="button" onClick={onContextMesh} aria-label="Open Context Mesh" title="What this chat knows and what was sent to the model"><Network size={16} /><span className="bar-label">Context Mesh</span></button>
      <button type="button" className="button" onClick={onTelemetry} aria-label="Open system telemetry" title="Models, memory and settings"><SlidersHorizontal size={16} /><span className="bar-label">System</span></button>
    </header>
  );
}
