import type { RuntimeStatus } from "../../lib/useRuntimeStatus";

const TONE: Record<RuntimeStatus["state"], string> = {
  checking: "checking",
  ready: "",
  "models-missing": "warning",
  "backend-offline": "offline",
  "database-offline": "offline",
  "ollama-offline": "offline",
};

export function StatusLight({ status }: { status: RuntimeStatus }) {
  return <span className="status-light" title={status.problem ?? undefined}><span className={`status-dot ${TONE[status.state]}`} aria-hidden="true" />{status.label}</span>;
}
