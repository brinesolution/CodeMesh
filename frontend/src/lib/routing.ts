import type { ChatMessage, MetricsData, Mode, RouteData, ValidationData } from "../api/types";
import { expertDisplayLabel, modelDisplayLabel } from "./format";

export const ROUTING_MODE_OPTIONS: readonly Mode[] = ["auto", "conversation", "stem", "coding"];

const expertRoutes = new Set<NonNullable<ChatMessage["route"]>>(["conversation", "stem", "coding"]);

function isExpertRoute(route: string | null | undefined): route is RouteData["expert"] {
  return route != null && expertRoutes.has(route);
}

/** An expert the user picked is stored with full confidence and no routing time, so a reloaded chat
 * can tell it from the router's choice, whatever mode the chat started with. */
export function wasPickedByUser(message: Pick<ChatMessage, "route_confidence" | "route_latency_ms">): boolean {
  return message.route_latency_ms === 0 && message.route_confidence === 1;
}

export function latestAssistantMessage(messages: ChatMessage[]) {
  return [...messages].reverse().find((message) => message.role === "assistant");
}

export function latestUserMessage(messages: ChatMessage[]) {
  return [...messages].reverse().find((message) => message.role === "user");
}

export function routeDataFromMessage(
  message: ChatMessage | undefined,
  preferredMode: Mode,
  fallback?: RouteData,
  sessionId?: string,
  routerModel?: string | null,
): RouteData | undefined {
  if (!message || message.role !== "assistant") return fallback;
  if (!isExpertRoute(message.route) || !message.model) return fallback;

  const restoredMode: Mode = wasPickedByUser(message) ? message.route : message.route_latency_ms != null ? "auto" : preferredMode;

  return {
    mode: restoredMode,
    expert: message.route,
    confidence: message.route_confidence ?? null,
    reason: "", // not stored with the message
    router_model: restoredMode === "auto" ? routerModel ?? null : null,
    latency_ms: message.route_latency_ms ?? null,
    routing_fallback: false,
    low_confidence: false,
    expert_name: expertDisplayLabel(message.route) ?? message.route,
    expert_model: message.model,
    expert_model_label: modelDisplayLabel(message.model) ?? message.model,
    session_id: sessionId,
  };
}

export function metricsDataFromMessage(message: ChatMessage | undefined, fallback?: MetricsData): MetricsData | undefined {
  const model = message?.model ?? fallback?.model;
  if (!model) return fallback;
  return {
    route_latency_ms: message?.route_latency_ms ?? fallback?.route_latency_ms ?? null,
    model_switch_latency_ms: fallback?.model_switch_latency_ms ?? null,
    generation_latency_ms: message?.generation_latency_ms ?? fallback?.generation_latency_ms ?? null,
    total_latency_ms: fallback?.total_latency_ms ?? message?.generation_latency_ms ?? null,
    model,
    telemetry: fallback?.telemetry,
  };
}

export function validationDataFromMessage(message: ChatMessage | undefined, fallback?: ValidationData): ValidationData | undefined {
  if (!message?.validation_status) return fallback;
  const kind = message.route === "coding" ? "code" : message.route === "stem" ? "stem" : "none";
  return { kind, status: message.validation_status, detail: message.validation_status === "valid" ? "Passed" : undefined };
}
