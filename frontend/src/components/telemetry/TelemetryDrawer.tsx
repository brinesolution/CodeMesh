import { X } from "lucide-react";
import { useRef, useState, type KeyboardEvent } from "react";

import type { ChatMessage, ModelConfiguration, ModelRole } from "../../api/types";
import { useModalFocus } from "../../lib/useModalFocus";
import type { Resource } from "../../lib/useResource";
import { ContextIntelligenceSettings } from "./ContextIntelligenceSettings";
import { MemoryContextPanel } from "./MemoryContextPanel";
import { ModelConfigurationPanel } from "./ModelConfigurationPanel";
import { OverviewPanel } from "./OverviewPanel";

export type DrawerTab = "overview" | "models" | "memory" | "context";

const TABS: ReadonlyArray<{ id: DrawerTab; label: string }> = [
  { id: "overview", label: "Overview" },
  { id: "models", label: "Models" },
  { id: "memory", label: "Memory" },
  { id: "context", label: "Context" },
];

interface Props {
  initialTab?: DrawerTab;
  sessionId: string | null;
  lastAnswer?: ChatMessage;
  models: Resource<ModelConfiguration>;
  onAssignModel: (role: ModelRole, model: string) => void;
  onResetModels: () => void;
  onClose: () => void;
}

/** Mounted while it is open, so its panels only load and poll while someone looks at them. */
export function TelemetryDrawer({ initialTab = "overview", sessionId, lastAnswer, models, onAssignModel, onResetModels, onClose }: Props) {
  const [activeTab, setActiveTab] = useState<DrawerTab>(initialTab);
  const dialogRef = useRef<HTMLElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  useModalFocus(dialogRef, onClose, { initialFocusRef: closeRef });

  const onTabKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    const edge = event.key === "Home" ? 0 : event.key === "End" ? TABS.length - 1 : null;
    if (!step && edge === null) return;
    event.preventDefault();
    const current = TABS.findIndex((tab) => tab.id === activeTab);
    const next = TABS[edge ?? (current + step + TABS.length) % TABS.length]!;
    setActiveTab(next.id);
    document.getElementById(`telemetry-tab-${next.id}`)?.focus();
  };

  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} aria-hidden="true" />
      <aside ref={dialogRef} className="telemetry" role="dialog" aria-modal="true" aria-label="System telemetry" tabIndex={-1}>
        <div className="telemetry-head"><h2>System</h2><button ref={closeRef} type="button" className="icon-button" onClick={onClose} aria-label="Close telemetry"><X size={18} /></button></div>
        <div className="tabs" aria-label="System panel sections" role="tablist" onKeyDown={onTabKeyDown}>
          {TABS.map((tab) => <button key={tab.id} id={`telemetry-tab-${tab.id}`} type="button" role="tab" aria-selected={activeTab === tab.id} aria-controls="telemetry-panel" tabIndex={activeTab === tab.id ? 0 : -1} onClick={() => setActiveTab(tab.id)}>{tab.label}</button>)}
        </div>
        <div id="telemetry-panel" className="telemetry-body" role="tabpanel" aria-labelledby={`telemetry-tab-${activeTab}`}>
          {activeTab === "overview" && <OverviewPanel lastAnswer={lastAnswer} />}
          {activeTab === "models" && <ModelConfigurationPanel configuration={models.data} error={models.error} busy={models.busy} onRefresh={() => void models.refresh()} onAssign={onAssignModel} onReset={onResetModels} />}
          {activeTab === "memory" && <MemoryContextPanel sessionId={sessionId} />}
          {activeTab === "context" && <ContextIntelligenceSettings />}
        </div>
      </aside>
    </>
  );
}
