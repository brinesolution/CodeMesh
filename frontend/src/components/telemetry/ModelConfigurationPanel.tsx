import { AlertTriangle, RefreshCw, RotateCcw, Split } from "lucide-react";

import type { ModelConfiguration, ModelRole } from "../../api/types";
import { EXPERTS } from "../../lib/experts";
import { formatBytes } from "../../lib/format";

interface Props {
  configuration: ModelConfiguration | null;
  error: string | null;
  busy: boolean;
  onRefresh: () => void;
  onAssign: (role: ModelRole, model: string) => void;
  onReset: () => void;
}

const ROLES = [
  { key: "router", label: "Router", icon: Split, hint: "Picks the expert and writes the memory and summary" },
  { key: "conversation", ...EXPERTS.conversation },
  { key: "stem", ...EXPERTS.stem },
  { key: "coding", ...EXPERTS.coding },
] as const;

export function ModelConfigurationPanel({ configuration, error, busy, onRefresh, onAssign, onReset }: Props) {
  const installed = configuration?.available_models ?? [];
  return (
    <section className="panel-section" aria-labelledby="models-heading">
      <div className="panel-heading">
        <div>
          <h3 id="models-heading">Which model does what</h3>
          <p>Any model installed in Ollama can take a role. The choice is kept after a restart.</p>
        </div>
        <button type="button" className="icon-button" onClick={onRefresh} disabled={busy} aria-label="Refresh models" title="Refresh models"><RefreshCw size={16} className={busy ? "spin" : ""} /></button>
      </div>
      {error && <div className="notice error" role="alert"><AlertTriangle size={15} aria-hidden="true" /><span>{error}</span></div>}
      {!configuration && !error && <p className="panel-empty">Looking for installed models…</p>}
      {configuration && <>
        {!configuration.ollama_reachable
          ? <div className="notice"><AlertTriangle size={15} aria-hidden="true" /><span>Ollama is not running, so the installed models cannot be listed.</span></div>
          : installed.length === 0 && <div className="notice"><AlertTriangle size={15} aria-hidden="true" /><span>Ollama has no models yet. Run .\scripts\pull-models.ps1 to download the four default ones.</span></div>}
        {ROLES.map(({ key, label, icon: Icon, hint }) => {
          const selected = configuration.assignments[key];
          const missing = !installed.some((model) => model.name === selected);
          return (
            <label className="model-role" key={key} data-expert={key === "router" ? "auto" : key}>
              <span><Icon size={15} aria-hidden="true" />{label}</span>
              <select className="field" aria-label={`${label} model`} value={selected} disabled={busy || installed.length === 0} onChange={(event) => onAssign(key, event.target.value)}>
                {missing && <option value={selected}>{selected} (not installed)</option>}
                {installed.map((model) => <option value={model.name} key={model.name}>{model.name}{model.size_bytes ? ` · ${formatBytes(model.size_bytes)}` : ""}</option>)}
              </select>
              <small>{hint}</small>
            </label>
          );
        })}
        <div className="panel-footer"><span>{installed.length} installed</span><button type="button" className="button" onClick={onReset} disabled={busy}><RotateCcw size={14} />Restore defaults</button></div>
      </>}
    </section>
  );
}
