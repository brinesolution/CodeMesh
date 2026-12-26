import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type { ModelRole, RuntimeHealth } from "../api/types";
import { modeLabel } from "./format";

export type RuntimeState = "checking" | "ready" | "backend-offline" | "database-offline" | "ollama-offline" | "models-missing";

export interface RuntimeStatus {
  state: RuntimeState;
  /** Short text for the status light. */
  label: string;
  /** What is wrong and how to fix it; null when nothing is. */
  problem: string | null;
  missingModels: Array<{ role: ModelRole; model: string }>;
}

const READY_POLL_MS = 20_000;
const PROBLEM_POLL_MS = 4_000;

const CHECKING: RuntimeStatus = { state: "checking", label: "Checking…", problem: null, missingModels: [] };
const BACKEND_OFFLINE: RuntimeStatus = {
  state: "backend-offline",
  label: "Backend offline",
  problem: "The CodeMesh backend is not running. Start it with .\\scripts\\dev.ps1; this page reconnects by itself.",
  missingModels: [],
};

export function describeHealth(health: RuntimeHealth): RuntimeStatus {
  if (health.database === "down") {
    return { state: "database-offline", label: "Database error", problem: "The local database cannot be opened, so chats cannot be loaded or saved. Check that the disk is not full and that backend\\data is writable.", missingModels: [] };
  }
  if (health.ollama === "down") {
    return { state: "ollama-offline", label: "Ollama offline", problem: "Ollama is not running, so no model can answer. Start Ollama; this page reconnects by itself.", missingModels: [] };
  }
  const missingModels = health.models.filter((model) => !model.installed).map((model) => ({ role: model.key, model: model.model }));
  if (missingModels.length > 0) {
    const names = missingModels.map(({ role, model }) => `${model} (${role === "router" ? "Router" : modeLabel(role)})`).join(", ");
    return {
      state: "models-missing",
      label: missingModels.length === 1 ? "1 model missing" : `${missingModels.length} models missing`,
      problem: `Not installed in Ollama: ${names}. Run .\\scripts\\pull-models.ps1 or choose an installed model.`,
      missingModels,
    };
  }
  return { state: "ready", label: "Ready", problem: null, missingModels: [] };
}

/** Whether a question can be answered right now: the backend, its database, Ollama and the chosen models. */
export function useRuntimeStatus(): { status: RuntimeStatus; refresh: () => Promise<void> } {
  const [status, setStatus] = useState<RuntimeStatus>(CHECKING);
  const sequence = useRef(0);

  const refresh = useCallback(async () => {
    const id = ++sequence.current;
    let next: RuntimeStatus;
    try {
      next = describeHealth(await api.health());
    } catch {
      next = BACKEND_OFFLINE;
    }
    // Keep the previous object when nothing changed, so a quiet poll re-renders nothing.
    if (id === sequence.current) setStatus((current) => (current.state === next.state && current.problem === next.problem ? current : next));
  }, []);

  const settled = status.state === "ready";
  useEffect(() => {
    const check = () => { if (!document.hidden) void refresh(); };
    const timer = window.setInterval(check, settled ? READY_POLL_MS : PROBLEM_POLL_MS);
    window.addEventListener("focus", check);
    document.addEventListener("visibilitychange", check);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", check);
      document.removeEventListener("visibilitychange", check);
    };
  }, [refresh, settled]);

  useEffect(() => {
    void refresh();
    return () => { sequence.current += 1; };
  }, [refresh]);

  return { status, refresh };
}
