import type { RouteData, ValidationData } from "../../api/types";
import { formatMs } from "../../lib/format";

interface Props { route: RouteData; validation?: ValidationData; loadLatency?: number | null; generationLatency?: number | null; }

/** One line: who chose the expert, and how sure the router was. */
export function routeSummary(route: RouteData): string {
  if (route.mode !== "auto") return "Chosen by you";
  return route.confidence == null ? "Chosen by Auto" : `Chosen by Auto, ${Math.round(route.confidence * 100)}% sure`;
}

export function RoutingTrace({ route, validation, loadLatency, generationLatency }: Props) {
  const facts: Array<[string, string | null]> = [
    ["Router", route.mode === "auto" ? route.router_model ?? "Not recorded" : null],
    ["Routing", route.mode === "auto" ? formatMs(route.latency_ms) : null],
    ["Reading the context", formatMs(route.context_latency_ms)],
    ["Loading the model", formatMs(loadLatency)],
    ["Writing the answer", formatMs(generationLatency)],
    ["Earlier chat used", route.requires_history == null ? null : route.requires_history ? `${route.recent_turns_needed ?? 0} turns${route.requires_summary ? " and the summary" : ""}` : "Not needed"],
    ["Topic", route.topic ?? null],
    ["Check", validation && validation.status !== "not_applicable" ? validation.status === "valid" ? validation.detail ?? "Passed" : validation.status.replaceAll("_", " ") : null],
  ];
  return (
    <div className="route-details">
      {route.reason && <p>{route.reason}</p>}
      <dl className="facts">{facts.filter(([, value]) => value != null).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    </div>
  );
}
