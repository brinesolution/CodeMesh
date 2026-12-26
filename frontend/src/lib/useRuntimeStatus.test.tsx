import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ api: { health: vi.fn() } }));
vi.mock("../api/client", () => mocks);

import type { RuntimeHealth } from "../api/types";
import { describeHealth, useRuntimeStatus } from "./useRuntimeStatus";

const healthy: RuntimeHealth = {
  status: "ok", backend: "up", ollama: "up", database: "up",
  models: [
    { key: "router", model: "qwen3:0.6b", installed: true },
    { key: "coding", model: "qwen2.5-coder:3b", installed: true },
  ],
};

describe("describeHealth", () => {
  it("is ready only when the database, Ollama and every chosen model are available", () => {
    expect(describeHealth(healthy)).toMatchObject({ state: "ready", problem: null });
    expect(describeHealth({ ...healthy, database: "down" }).state).toBe("database-offline");
    expect(describeHealth({ ...healthy, ollama: "down", models: healthy.models.map((model) => ({ ...model, installed: false })) }).state).toBe("ollama-offline");
  });

  it("names each missing model and the job it was chosen for", () => {
    const status = describeHealth({ ...healthy, models: [healthy.models[0]!, { key: "coding", model: "qwen2.5-coder:3b", installed: false }] });
    expect(status.label).toBe("1 model missing");
    expect(status.problem).toContain("qwen2.5-coder:3b (Coding)");
    expect(status.missingModels).toEqual([{ role: "coding", model: "qwen2.5-coder:3b" }]);
  });
});

describe("useRuntimeStatus", () => {
  beforeEach(() => { vi.useFakeTimers({ shouldAdvanceTime: true }); mocks.api.health.mockReset(); });
  afterEach(() => { vi.useRealTimers(); });

  it("reports a running backend with Ollama down as offline, then recovers by itself", async () => {
    mocks.api.health.mockResolvedValue({ ...healthy, ollama: "down" });
    const { result } = renderHook(() => useRuntimeStatus());
    expect(result.current.status.state).toBe("checking");
    await waitFor(() => expect(result.current.status.state).toBe("ollama-offline"));

    mocks.api.health.mockResolvedValue(healthy);
    await act(async () => { await vi.advanceTimersByTimeAsync(4_000); });
    expect(result.current.status.state).toBe("ready");
  });

  it("reports a backend that does not answer", async () => {
    mocks.api.health.mockRejectedValue(new TypeError("Failed to fetch"));
    const { result } = renderHook(() => useRuntimeStatus());
    await waitFor(() => expect(result.current.status.state).toBe("backend-offline"));
    expect(result.current.status.problem).toContain("dev.ps1");
  });

  it("ignores a slow old reply that arrives after a newer one", async () => {
    let answerFirst!: (value: RuntimeHealth) => void;
    mocks.api.health.mockImplementationOnce(() => new Promise((resolve) => { answerFirst = resolve; }));
    const { result } = renderHook(() => useRuntimeStatus());
    mocks.api.health.mockResolvedValue(healthy);
    await act(async () => { await result.current.refresh(); });
    await act(async () => { answerFirst({ ...healthy, ollama: "down" }); });
    expect(result.current.status.state).toBe("ready");
  });
});
