import { useEffect, useState } from "react";

import { api } from "../../api/client";
import type { ChatMessage, SystemSnapshot } from "../../api/types";
import { expertDisplayLabel, formatBytes, formatMs, formatPercent, modelDisplayLabel } from "../../lib/format";
import { metricsDataFromMessage, routeDataFromMessage } from "../../lib/routing";
import { routeSummary } from "../routing/RoutingTrace";

const POLL_MS = 2000;

function Meter({ label, value, detail }: { label: string; value: number | null | undefined; detail: string }) {
  return <div className="metric-row"><span>{label}</span><div className="meter"><span style={{ width: `${Math.max(0, Math.min(100, value ?? 0))}%` }} /></div><span>{detail}</span></div>;
}

function share(used: number | null | undefined, total: number | null | undefined): number | null {
  return used && total ? (used / total) * 100 : null;
}

function Values({ rows }: { rows: Array<[label: string, value: string | null | undefined]> }) {
  return <dl className="value-list">{rows.filter(([, value]) => value).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>;
}

export function OverviewPanel({ lastAnswer }: { lastAnswer?: ChatMessage }) {
  /** undefined: not asked yet; null: the backend did not answer. */
  const [system, setSystem] = useState<SystemSnapshot | null | undefined>(undefined);
  useEffect(() => {
    let current = true;
    const poll = () => { void api.system().catch(() => null).then((next) => { if (current) setSystem(next); }); };
    poll();
    const timer = window.setInterval(poll, POLL_MS);
    return () => { current = false; window.clearInterval(timer); };
  }, []);

  const route = lastAnswer?.route_data ?? routeDataFromMessage(lastAnswer, "auto");
  const metrics = lastAnswer?.metrics_data ?? metricsDataFromMessage(lastAnswer);
  const sent = metrics?.context;
  return (
    <>
      <section className="panel-section">
        <h3>Last answer</h3>
        {!route ? <p className="panel-note">Ask something to see who answered and how long each step took.</p> : <Values rows={[
          ["Answered by", expertDisplayLabel(route.expert)],
          ["Model", modelDisplayLabel(route.expert_model)],
          ["Choice", routeSummary(route)],
          ["Routing", route.mode === "auto" ? formatMs(route.latency_ms) : null],
          ["Loading the model", formatMs(metrics?.model_switch_latency_ms)],
          ["Writing the answer", formatMs(metrics?.generation_latency_ms)],
          ["Sent along", sent && [`${sent.recent_message_count} messages`, `${sent.memory_item_count} notes`, ...(sent.summary_included ? ["summary"] : [])].join(", ")],
        ]} />}
      </section>
      <section className="panel-section">
        <h3>This computer</h3>
        <Meter label="CPU" value={system?.cpu_percent} detail={formatPercent(system?.cpu_percent)} />
        <Meter label="RAM" value={share(system?.ram_used_bytes, system?.ram_total_bytes)} detail={system ? `${formatBytes(system.ram_used_bytes)} / ${formatBytes(system.ram_total_bytes)}` : "—"} />
        <Meter label="GPU" value={system?.gpu_utilization_percent} detail={formatPercent(system?.gpu_utilization_percent)} />
        <Meter label="VRAM" value={share(system?.vram_used_bytes, system?.vram_total_bytes)} detail={system ? `${formatBytes(system.vram_used_bytes)} / ${formatBytes(system.vram_total_bytes)}` : "—"} />
        <Values rows={[
          ["Graphics card", system ? system.gpu_name ?? "Not found" : null],
          ["Model in memory", system ? modelDisplayLabel(system.active_model) ?? "None" : null],
          ["Ollama", system === undefined ? "Checking…" : system === null ? "Unknown, the backend is offline" : system.ollama_reachable ? "Running" : "Not running"],
        ]} />
      </section>
    </>
  );
}
